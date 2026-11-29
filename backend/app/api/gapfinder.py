import asyncio
import copy
import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Literal

import google.generativeai as genai
from langchain_core.runnables import RunnableConfig
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select

from app.api.deps import get_current_user
from app.db.models import Document, DocumentChunk, PyqQuestion, QuizAttempt, QuizResponse, RevisionPlan, Topic, TopicMastery
from app.db.session import AsyncSessionLocal
from app.graph.workflow import build_gapfinder_graph, generate_output, retrieve_chunks, verify_citations
from app.graph.workflow import parse_json
from app.graph.state import GapFinderState
from app.models.user import UserOut
from app.services.gap_engine import (
    build_revision_days,
    latest_mastery,
    revision_change_summary,
    score_responses,
)
from app.services.ingestion import embed_text, extract_pages, split_text
from app.services.topic_mapping import extract_exam_questions, extract_exam_year, parse_syllabus_text
from app.core.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)


class SyllabusTopic(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    subtopics: list["SyllabusTopic"] = Field(default_factory=list)


class SyllabusUnit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    topics: list[SyllabusTopic] = Field(default_factory=list)


class SyllabusOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    units: list[SyllabusUnit] = Field(min_length=1)


class PastPaperQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_text: str = Field(min_length=12, max_length=2000)
    exam_year: str | None = None
    marks: int = Field(default=1, ge=1)


class PastPaperOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questions: list[PastPaperQuestion] = Field(default_factory=list)


class QuizGenerateInput(BaseModel):
    mode: Literal["diagnostic", "retest"] = "diagnostic"
    topic_ids: list[str] = Field(default_factory=list)


class QuizSubmissionItem(BaseModel):
    topic_id: str
    question_text: str
    selected_option: Literal["A", "B", "C", "D"]
    correct_option: Literal["A", "B", "C", "D"]
    explanation: str
    cited_chunk_id: str


class QuizSubmitInput(BaseModel):
    mode: Literal["diagnostic", "retest"] = "diagnostic"
    responses: list[QuizSubmissionItem]


class ExplainInput(BaseModel):
    topic_id: str
    topic_name: str
    question: str


class RevisionInput(BaseModel):
    available_days: int = Field(default=5, ge=1, le=60)
    hours_per_day: float = Field(default=2.0, ge=0.5, le=24)


async def run_graph(state: GapFinderState) -> GapFinderState:
    graph = build_gapfinder_graph()
    async with AsyncSessionLocal() as db:
        config: RunnableConfig = {"configurable": {"db": db}}
        if graph:
            return await graph.ainvoke(state, config=config)
        state = await retrieve_chunks(state, config)
        while True:
            state = await generate_output(state)
            state = await verify_citations(state)
            if not state.get("retry_generation"):
                return state


@router.post("/index")
async def index_documents(current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        documents = (await db.scalars(select(Document).where(Document.user_id == current_user.id))).all()
        indexed_chunks = 0
        for document in documents:
            await db.execute(DocumentChunk.__table__.delete().where(DocumentChunk.document_id == document.id))
            document_chunk_count = 0
            for page in extract_pages(document.storage_uri):
                for piece in split_text(page["text"]):
                    embedding = await embed_text(piece)
                    chunk = DocumentChunk(
                        user_id=current_user.id,
                        document_id=document.id,
                        doc_type=document.doc_type,
                        page_number=page["page_number"],
                        section_title=page["section_title"],
                        content=piece,
                        embedding=embedding,
                    )
                    db.add(chunk)
                    indexed_chunks += 1
                    document_chunk_count += 1
            document.chunk_count = document_chunk_count
        await db.commit()
    return {"documents": len(documents), "chunk_count": indexed_chunks}


async def extract_syllabus_tree(text: str) -> list[dict]:
    if not settings.GEMINI_API_KEY or "REPLACE" in settings.GEMINI_API_KEY:
        return parse_syllabus_text(text)

    genai.configure(api_key=settings.GEMINI_API_KEY)
    model = genai.GenerativeModel(settings.GEMINI_MODEL)
    prompt = (
        "Extract a hierarchical syllabus from the source text. Preserve the source's terms. "
        "Return only JSON with shape {\"units\":[{\"name\":\"Unit name\","
        "\"topics\":[{\"name\":\"Topic name\",\"subtopics\":[{\"name\":\"Subtopic name\","
        "\"subtopics\":[]}]}]}]}. Do not invent topics. Ensure every topic and subtopic "
        "is supported by the source.\n\nSOURCE:\n" + text
    )
    response = await asyncio.to_thread(
        model.generate_content,
        prompt,
        generation_config={"response_mime_type": "application/json"},
    )
    try:
        output = SyllabusOutput.model_validate(parse_json(response.text))
    except (ValueError, ValidationError) as exc:
        logger.exception("Gemini returned syllabus JSON that failed Pydantic validation")
        raise HTTPException(status_code=502, detail="Gemini returned an invalid syllabus structure") from exc

    def serialize_topic(topic: SyllabusTopic) -> dict:
        return {
            "name": topic.name,
            "children": [serialize_topic(child) for child in topic.subtopics],
        }

    return [
        {
            "name": unit.name,
            "children": [serialize_topic(topic) for topic in unit.topics],
        }
        for unit in output.units
    ]


@router.post("/syllabus/parse")
async def parse_syllabus(current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        syllabus = await db.scalar(select(Document).where(Document.user_id == current_user.id, Document.doc_type == "syllabus"))
        if not syllabus:
            raise HTTPException(status_code=404, detail="Upload a syllabus first")
        chunks = (await db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == syllabus.id))).all()
        if not chunks:
            raise HTTPException(status_code=422, detail="Index the syllabus document before parsing it")
    tree = await extract_syllabus_tree("\n\n".join(chunk.content for chunk in chunks))
    if not tree:
        raise HTTPException(status_code=422, detail="No syllabus topics could be extracted")
    created = 0
    updated = 0

    async with AsyncSessionLocal() as db:
        existing_topics = (await db.scalars(
            select(Topic).where(Topic.user_id == current_user.id, Topic.syllabus_doc_id == syllabus.id)
        )).all()
        existing_by_parent_and_name = {
            (topic.parent_id, topic.name.casefold()): topic
            for topic in existing_topics
        }

        async def persist_node(node: dict, parent_id: str | None, level: int) -> None:
            nonlocal created, updated
            name = node["name"].strip()[:255]
            key = (parent_id, name.casefold())
            topic = existing_by_parent_and_name.get(key)
            embedding = await embed_text(name)
            if topic is None:
                topic = Topic(
                    user_id=current_user.id,
                    syllabus_doc_id=syllabus.id,
                    parent_id=parent_id,
                    name=name,
                    level=level,
                    embedding=embedding,
                )
                db.add(topic)
                await db.flush()
                existing_by_parent_and_name[key] = topic
                created += 1
            else:
                topic.level = level
                topic.embedding = embedding
                updated += 1
            if level < 3:
                for child in node.get("children", []):
                    await persist_node(child, topic.id, level + 1)

        for unit in tree:
            await persist_node(unit, None, 1)
        await db.commit()
    tagged_chunks = await tag_note_chunks(current_user.id)
    return {
        "tree": tree,
        "count": sum(1 for _ in _walk_topic_tree(tree)),
        "created": created,
        "updated": updated,
        "note_chunks_tagged": tagged_chunks,
    }


def _walk_topic_tree(nodes: list[dict]):
    for node in nodes:
        yield node
        yield from _walk_topic_tree(node.get("children", []))


async def extract_pyq_questions(text: str) -> list[PastPaperQuestion]:
    if not settings.GEMINI_API_KEY or "REPLACE" in settings.GEMINI_API_KEY:
        return [
            PastPaperQuestion(
                question_text=question,
                exam_year=extract_exam_year(text),
                marks=1,
            )
            for question in extract_exam_questions(text)
        ]

    genai.configure(api_key=settings.GEMINI_API_KEY)
    model = genai.GenerativeModel(settings.GEMINI_MODEL)
    prompt = (
        "Extract each distinct exam question from the past-paper source. Do not invent, "
        "answer, or combine questions. Return only JSON with shape "
        "{\"questions\":[{\"question_text\":\"...\",\"exam_year\":\"2024\","
        "\"marks\":2}]}. Use null for unknown exam_year and 1 for unknown marks.\n\n"
        "SOURCE:\n" + text
    )
    response = await asyncio.to_thread(
        model.generate_content,
        prompt,
        generation_config={"response_mime_type": "application/json"},
    )
    try:
        output = PastPaperOutput.model_validate(parse_json(response.text))
    except (ValueError, ValidationError) as exc:
        logger.exception("Gemini returned past-paper JSON that failed Pydantic validation")
        raise HTTPException(status_code=502, detail="Gemini returned an invalid past-paper structure") from exc
    return output.questions


async def tag_note_chunks(user_id: str) -> int:
    async with AsyncSessionLocal() as db:
        chunks = (await db.scalars(select(DocumentChunk).where(
            DocumentChunk.user_id == user_id,
            DocumentChunk.doc_type == "notes",
        ))).all()
        updated_count = 0
        for chunk in chunks:
            if not chunk.embedding:
                chunk.topic_id = None
                continue
            nearest_result = (await db.execute(
                select(Topic, Topic.embedding.cosine_distance(chunk.embedding).label("distance"))
                .where(
                    Topic.user_id == user_id,
                    Topic.level == 2,
                    Topic.embedding.is_not(None),
                )
                .order_by(Topic.embedding.cosine_distance(chunk.embedding))
                .limit(1)
            )).first()
            if nearest_result:
                nearest, distance = nearest_result
                similarity = 1.0 - float(distance)
                if similarity > 0.40:
                    chunk.topic_id = nearest.id
                    updated_count += 1
                else:
                    chunk.topic_id = None
            else:
                chunk.topic_id = None
        await db.commit()
    return updated_count


@router.post("/pyq/map")
async def map_pyq(current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        past_papers = (await db.scalars(select(Document).where(Document.user_id == current_user.id, Document.doc_type == "past_paper"))).all()
        topics = (await db.scalars(select(Topic).where(
            Topic.user_id == current_user.id,
            Topic.level == 2,
            Topic.embedding.is_not(None),
        ))).all()
        if not topics:
            raise HTTPException(status_code=422, detail="Parse the syllabus and index notes before mapping past papers")
        paper_ids = [paper.id for paper in past_papers]
        if paper_ids:
            await db.execute(PyqQuestion.__table__.delete().where(PyqQuestion.document_id.in_(paper_ids)))
        for topic in topics:
            topic.pyq_frequency = 0

        mapped = 0
        for paper in past_papers:
            chunks = (await db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == paper.id))).all()
            for chunk in chunks:
                questions = await extract_pyq_questions(chunk.content)
                for question in questions:
                    question_text = question.question_text
                    question_embedding = await embed_text(question_text)
                    best_result = (await db.execute(
                        select(Topic, Topic.embedding.cosine_distance(question_embedding).label("distance"))
                        .where(
                            Topic.user_id == current_user.id,
                            Topic.level == 2,
                            Topic.embedding.is_not(None),
                        )
                        .order_by(Topic.embedding.cosine_distance(question_embedding))
                        .limit(1)
                    )).first()
                    if best_result:
                        best_topic, topic_distance = best_result
                        topic_similarity = max(0.0, 1.0 - float(topic_distance))
                        note_distance = await db.scalar(
                            select(DocumentChunk.embedding.cosine_distance(question_embedding))
                            .where(
                                DocumentChunk.user_id == current_user.id,
                                DocumentChunk.doc_type == "notes",
                                DocumentChunk.topic_id == best_topic.id,
                                DocumentChunk.embedding.is_not(None),
                            )
                            .order_by(DocumentChunk.embedding.cosine_distance(question_embedding))
                            .limit(1)
                        )
                        note_similarity = None if note_distance is None else max(0.0, 1.0 - float(note_distance))
                        confidence = max(0.0, min(1.0, topic_similarity if note_similarity is None else (
                            0.7 * topic_similarity + 0.3 * note_similarity
                        )))
                        db.add(PyqQuestion(
                            document_id=paper.id,
                            topic_id=best_topic.id,
                            question_text=question_text[:2000],
                            exam_year=question.exam_year or extract_exam_year(paper.title) or extract_exam_year(question_text),
                            marks=question.marks,
                            mapping_confidence=confidence,
                        ))
                        best_topic.pyq_frequency = (best_topic.pyq_frequency or 0) + 1
                        mapped += 1
        total = max(mapped, 1)
        for topic in topics:
            topic.exam_weight = 1.0 + (topic.pyq_frequency / total) * 2.0
        await db.commit()
    return {"mapped_questions": mapped, "topic_count": len(topics)}


@router.get("/topics/map")
async def topic_map(current_user: UserOut = Depends(get_current_user)):
    mastery = await latest_mastery(current_user.id)
    async with AsyncSessionLocal() as db:
        topics = (await db.scalars(select(Topic).where(Topic.user_id == current_user.id).order_by(Topic.name))).all()
        chunk_counts = dict((await db.execute(
            select(DocumentChunk.topic_id, func.count(DocumentChunk.id))
            .where(DocumentChunk.user_id == current_user.id, DocumentChunk.topic_id.is_not(None))
            .group_by(DocumentChunk.topic_id)
        )).all())

    nodes = {
        topic.id: {
            "id": topic.id,
            "name": topic.name,
            "level": topic.level,
            "parent_id": topic.parent_id,
            "pyq_frequency": topic.pyq_frequency,
            "exam_weight": round(topic.exam_weight, 2),
            "note_chunk_count": int(chunk_counts.get(topic.id, 0)),
            "mastery_status": mastery.get(topic.id, {}).get("status", "unattempted"),
            "mastery": mastery.get(topic.id, {}).get("accuracy"),
            "children": [],
        }
        for topic in topics
    }
    roots = []
    for topic in topics:
        node = nodes[topic.id]
        if topic.parent_id in nodes:
            nodes[topic.parent_id]["children"].append(node)
        else:
            roots.append(node)
    return {"topics": list(nodes.values()), "tree": roots}


@router.post("/quiz/generate")
async def generate_quiz(payload: QuizGenerateInput, current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        topics = (await db.scalars(select(Topic).where(Topic.user_id == current_user.id))).all()
    mastery = await latest_mastery(current_user.id)
    if payload.topic_ids:
        topics = [topic for topic in topics if topic.id in payload.topic_ids]
    elif payload.mode == "retest":
        weak_ids = {topic_id for topic_id, row in mastery.items() if row["status"] in {"weak", "medium"}}
        topics = [topic for topic in topics if topic.id in weak_ids]
    if not topics:
        raise HTTPException(status_code=404, detail="No eligible topics found. Parse a syllabus first.")

    questions = []
    traces = []
    for topic in topics[:6]:
        state = await run_graph({
            "task": "generate_quiz",
            "user_id": current_user.id,
            "topic_id": topic.id,
            "topic_name": topic.name,
            "citation_retries": 0,
        })
        traces.append({"topic_id": topic.id, **state["rag_inspector"]})
        if not state.get("abstained"):
            for generated_question in state.get("output", {}).get("questions", []):
                question = copy.deepcopy(generated_question)
                question["topic_id"] = topic.id
                question["topic_name"] = topic.name
                question["rag_trace"] = copy.deepcopy(state["rag_inspector"])
                questions.append(question)
        if len(questions) >= 12:
            break
    return {
        "mode": payload.mode,
        "questions": questions,
        "rag_inspector": {"available": True, "traces": traces},
    }


@router.post("/quiz/submit")
async def submit_quiz(payload: QuizSubmitInput, current_user: UserOut = Depends(get_current_user)):
    if not payload.responses:
        raise HTTPException(status_code=400, detail="At least one response is required")
    review = []
    async with AsyncSessionLocal() as db:
        attempts = (await db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == current_user.id).order_by(QuizAttempt.attempt_number.desc()))).all()
        attempt_count = attempts[0].attempt_number if attempts else 0
        attempt_number = int(attempt_count or 0) + 1
        topic_ids = {response.topic_id for response in payload.responses}
        topic_rows = (await db.scalars(
            select(Topic).where(Topic.user_id == current_user.id, Topic.id.in_(topic_ids))
        )).all()
        topic_map_rows = {topic.id: topic for topic in topic_rows}
        if topic_map_rows.keys() != topic_ids:
            raise HTTPException(status_code=400, detail="Quiz contains a topic that does not belong to this student")

        cited_chunk_ids = {response.cited_chunk_id for response in payload.responses}
        chunks = (await db.scalars(
            select(DocumentChunk).where(
                DocumentChunk.user_id == current_user.id,
                DocumentChunk.id.in_(cited_chunk_ids),
                DocumentChunk.doc_type == "notes",
            )
        )).all()
        chunk_map = {chunk.id: chunk for chunk in chunks}
        if chunk_map.keys() != cited_chunk_ids:
            raise HTTPException(status_code=400, detail="Quiz contains a citation that is not in this student's notes")
        document_ids = {chunk.document_id for chunk in chunks}
        documents = (await db.scalars(
            select(Document).where(
                Document.user_id == current_user.id,
                Document.id.in_(document_ids),
            )
        )).all()
        document_map = {document.id: document for document in documents}
        if document_map.keys() != document_ids:
            raise HTTPException(status_code=400, detail="A cited notes document is no longer available")

        response_maps = []
        for response in payload.responses:
            chunk = chunk_map[response.cited_chunk_id]
            is_correct = response.selected_option == response.correct_option
            response_maps.append({
                "topic_id": response.topic_id,
                "is_correct": is_correct,
                "question_text": response.question_text,
                "section_title": chunk.section_title,
                "page_number": chunk.page_number,
            })
        overall = sum(item["is_correct"] for item in response_maps) / len(response_maps)
        attempt = QuizAttempt(user_id=current_user.id, mode=payload.mode, attempt_number=attempt_number, overall_score=overall)
        db.add(attempt)
        await db.flush()

        snapshots = score_responses(response_maps, topic_map_rows)
        for item in payload.responses:
            chunk = chunk_map[item.cited_chunk_id]
            is_correct = item.selected_option == item.correct_option
            db.add(QuizResponse(
                attempt_id=attempt.id,
                topic_id=item.topic_id,
                cited_chunk_id=item.cited_chunk_id,
                question_text=item.question_text,
                selected_option=item.selected_option,
                correct_option=item.correct_option,
                is_correct=is_correct,
                explanation=item.explanation,
                quoted_snippet=chunk.content,
            ))
            review.append({
                "topic_id": item.topic_id,
                "topic_name": topic_map_rows[item.topic_id].name,
                "question_text": item.question_text,
                "selected_option": item.selected_option,
                "correct_option": item.correct_option,
                "is_correct": is_correct,
                "explanation": item.explanation,
                "quoted_snippet": chunk.content,
                "citation": {
                    "source_file": document_map[chunk.document_id].title,
                    "page_number": chunk.page_number,
                    "section_title": chunk.section_title,
                },
            })
        for snapshot in snapshots:
            db.add(TopicMastery(
                user_id=current_user.id,
                topic_id=snapshot["topic_id"],
                attempt_number=attempt_number,
                accuracy=snapshot["accuracy"],
                status=snapshot["status"],
                diagnostic_reason=snapshot["diagnostic_reason"],
                priority_score=snapshot["priority_score"],
            ))
        await db.commit()

    report = await generate_gap_report(current_user)
    await generate_revision_plan(
        RevisionInput(),
        current_user,
        auto_updated=payload.mode == "retest",
    )
    return {
        "attempt_number": attempt_number,
        "overall_score": round(overall, 4),
        "gap_report": report,
        "review": review,
    }


async def generate_gap_report(current_user: UserOut) -> dict:
    mastery = await latest_mastery(current_user.id)
    bands = {"weak": [], "medium": [], "strong": []}
    for row in mastery.values():
        bands[row["status"]].append(row)
    return {"bands": bands, "topic_count": sum(len(rows) for rows in bands.values())}


@router.get("/gap-report")
async def gap_report(current_user: UserOut = Depends(get_current_user)):
    return await generate_gap_report(current_user)


@router.post("/explain")
async def explain(payload: ExplainInput, current_user: UserOut = Depends(get_current_user)):
    state = await run_graph({
        "task": "explain_topic",
        "user_id": current_user.id,
        "topic_id": payload.topic_id,
        "topic_name": payload.topic_name,
        "question": payload.question,
        "citation_retries": 0,
    })
    return {
        "abstained": state["abstained"],
        "answer": state["output"].get("answer", "") if isinstance(state["output"], dict) else "",
        "citations": state["output"].get("hydrated_citations", []) if isinstance(state["output"], dict) else [],
        "rag_trace": state["rag_inspector"],
    }


async def generate_revision_plan(
    payload: RevisionInput,
    current_user: UserOut,
    auto_updated: bool = False,
) -> dict:
    mastery = await latest_mastery(current_user.id)
    async with AsyncSessionLocal() as db:
        topic_rows = (await db.scalars(select(Topic).where(Topic.user_id == current_user.id))).all()
        plans = (await db.scalars(
            select(RevisionPlan).where(RevisionPlan.user_id == current_user.id).order_by(RevisionPlan.version.desc())
        )).all()
        mastery_history = (await db.scalars(
            select(TopicMastery)
            .where(TopicMastery.user_id == current_user.id)
            .order_by(TopicMastery.attempt_number.desc(), TopicMastery.created_at.desc())
        )).all()
        note_rows = []
        if topic_rows:
            note_rows = (await db.execute(
                select(DocumentChunk, Document.title)
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(
                    DocumentChunk.user_id == current_user.id,
                    DocumentChunk.doc_type == "notes",
                    DocumentChunk.topic_id.in_([topic.id for topic in topic_rows]),
                )
                .order_by(DocumentChunk.page_number)
            )).all()

    source_refs: dict[str, list[dict]] = defaultdict(list)
    seen_refs: dict[str, set[tuple]] = defaultdict(set)
    for chunk, source_file in note_rows:
        reference = (source_file, chunk.page_number, chunk.section_title)
        if reference in seen_refs[chunk.topic_id] or len(source_refs[chunk.topic_id]) >= 4:
            continue
        seen_refs[chunk.topic_id].add(reference)
        source_refs[chunk.topic_id].append({
            "source_file": source_file,
            "page_number": chunk.page_number,
            "section_title": chunk.section_title,
        })

    rows = []
    for topic in topic_rows:
        row = mastery.get(topic.id, {
            "accuracy": 0.0,
            "status": "weak",
            "priority_score": (1.0 - 0.0) * topic.exam_weight,
        })
        rows.append({
            "topic_id": topic.id,
            "topic_name": topic.name,
            "status": row["status"],
            "accuracy": row["accuracy"],
            "priority_score": row["priority_score"],
            "exam_weight": topic.exam_weight,
            "source_refs": source_refs[topic.id],
        })
    day_plans = build_revision_days(rows, payload.available_days, payload.hours_per_day)

    previous = plans[0] if plans else None
    version = (previous.version + 1) if previous else 1
    change_summary = "Initial plan created from the current topic diagnosis."
    if previous and auto_updated:
        seen_latest: set[str] = set()
        previous_mastery = {}
        for record in mastery_history:
            if record.topic_id not in seen_latest:
                seen_latest.add(record.topic_id)
            elif record.topic_id not in previous_mastery:
                previous_mastery[record.topic_id] = record
        change_summary = revision_change_summary(
            rows,
            previous_mastery,
            previous.plan_json,
            {"days": day_plans},
        )
    elif previous:
        change_summary = (
            f"Plan regenerated for {payload.available_days} days at "
            f"{payload.hours_per_day:g} hours per day."
        )
    plan_json = {"days": day_plans, "auto_updated": auto_updated}
    async with AsyncSessionLocal() as db:
        plan = RevisionPlan(
            user_id=current_user.id,
            version=version,
            available_days=payload.available_days,
            hours_per_day=payload.hours_per_day,
            plan_json=plan_json,
            change_summary=change_summary,
        )
        db.add(plan)
        await db.commit()
        await db.refresh(plan)
    return {
        "id": plan.id,
        "version": plan.version,
        "available_days": plan.available_days,
        "hours_per_day": plan.hours_per_day,
        "plan": plan_json,
        "change_summary": change_summary,
        "auto_updated": auto_updated,
    }


@router.post("/revision-plan")
async def revision_plan(payload: RevisionInput, current_user: UserOut = Depends(get_current_user)):
    return await generate_revision_plan(payload, current_user)


@router.get("/revision-plan")
async def latest_revision_plan(current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        plan = await db.scalar(
            select(RevisionPlan).where(RevisionPlan.user_id == current_user.id).order_by(RevisionPlan.version.desc())
        )
    if not plan:
        return await generate_revision_plan(RevisionInput(), current_user)
    return {
        "id": plan.id,
        "version": plan.version,
        "available_days": plan.available_days,
        "hours_per_day": plan.hours_per_day,
        "plan": plan.plan_json,
        "change_summary": plan.change_summary,
        "auto_updated": plan.plan_json.get("auto_updated", False),
    }


@router.get("/analytics/progress")
async def progress(current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        attempts = (await db.scalars(
            select(QuizAttempt).where(QuizAttempt.user_id == current_user.id).order_by(QuizAttempt.attempt_number)
        )).all()
        masteries = (await db.scalars(
            select(TopicMastery).where(TopicMastery.user_id == current_user.id).order_by(TopicMastery.attempt_number)
        )).all()
        topics = (await db.scalars(select(Topic).where(Topic.user_id == current_user.id))).all()
    topic_names = {topic.id: topic.name for topic in topics}
    by_topic: dict[str, list[dict]] = defaultdict(list)
    for row in masteries:
        by_topic[row.topic_id].append({
            "attempt_number": row.attempt_number,
            "accuracy": row.accuracy,
            "status": row.status,
        })
    deltas = []
    for topic_id, points in by_topic.items():
        first = points[0]["accuracy"] if points else 0.0
        latest = points[-1]["accuracy"] if points else 0.0
        deltas.append({
            "topic_id": topic_id,
            "topic_name": topic_names.get(topic_id, "Unknown"),
            "first": round(first, 4),
            "latest": round(latest, 4),
            "delta": round(latest - first, 4),
            "points": points,
        })
    return {
        "attempts": [
            {"attempt_number": attempt.attempt_number, "overall_score": round(attempt.overall_score, 4)}
            for attempt in attempts
        ],
        "topic_deltas": deltas,
    }


@router.get("/analytics/class-gaps")
async def class_gaps(current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        topics = (await db.scalars(select(Topic))).all()
        rows = (await db.scalars(select(TopicMastery))).all()
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        grouped[row.topic_id].append(row.accuracy)
    names = {topic.id: topic.name for topic in topics}
    return {
        "topics": [
            {
                "topic_id": topic_id,
                "topic_name": names.get(topic_id, "Unknown"),
                "average_accuracy": round(sum(scores) / len(scores), 4),
                "student_count": len(scores),
            }
            for topic_id, scores in grouped.items()
        ]
    }
