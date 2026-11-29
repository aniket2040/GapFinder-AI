import json
import math
from typing import Any

import google.generativeai as genai
from langchain_core.runnables import RunnableConfig
from sqlalchemy import select

from app.core.config import settings
from app.db.models import Document, DocumentChunk
from app.db.session import AsyncSessionLocal
from app.graph.state import ExplainOutput, GapFinderState, QuizBatchOutput, RetrievedChunk

MAX_CITATION_RETRIES = 1


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0


def citation_retry_route(state: GapFinderState) -> str:
    return "retry" if state.get("retry_generation") else "done"


async def retrieve_chunks(
    state: GapFinderState,
    config: RunnableConfig | None = None,
) -> GapFinderState:
    from app.services.ingestion import embed_text

    query = state.get("topic_name") or state.get("question") or "explanation"
    query_embedding = await embed_text(query)

    async def fetch(db):
        filters = [
            DocumentChunk.user_id == state["user_id"],
            DocumentChunk.doc_type == "notes",
            DocumentChunk.embedding.is_not(None),
        ]
        if state.get("topic_id"):
            filters.append(
                (DocumentChunk.topic_id == state["topic_id"]) | (DocumentChunk.topic_id.is_(None))
            )
        statement = (
            select(DocumentChunk)
            .where(*filters)
            .order_by(DocumentChunk.embedding.cosine_distance(query_embedding))
            .limit(5)
        )
        top_rows = (await db.scalars(statement)).all()
        document_ids = {row.document_id for row in top_rows}
        documents = {}
        if document_ids:
            document_rows = (await db.scalars(
                select(Document).where(Document.id.in_(document_ids))
            )).all()
            documents = {document.id: document for document in document_rows}
        return top_rows, documents

    db = (config or {}).get("configurable", {}).get("db")
    if db is None:
        async with AsyncSessionLocal() as session:
            top_rows, documents = await fetch(session)
    else:
        top_rows, documents = await fetch(db)

    ranked = []
    for row in top_rows:
        score = cosine(query_embedding, list(row.embedding))
        ranked.append((score, row))
    top = ranked
    retrieved = []
    for score, row in top:
        document = documents.get(row.document_id)
        retrieved.append(RetrievedChunk(
            chunk_id=row.id,
            content=row.content,
            source_file=document.title if document else "Unknown",
            page_number=row.page_number,
            section_title=row.section_title,
            similarity=round(max(-1.0, min(1.0, score)), 4),
        ).model_dump())

    top_similarity = top[0][0] if top else 0.0
    state["retrieved_chunks"] = retrieved
    state["abstained"] = top_similarity < 0.45
    state["rag_inspector"] = {
        "step": "retrieval",
        "threshold": 0.45,
        "top_similarity": round(top_similarity, 4),
        "retrieved_chunks": retrieved,
        "abstained": state["abstained"],
    }
    return state


def parse_json(text: str) -> Any:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end >= start:
        cleaned = cleaned[start:end + 1]
    return json.loads(cleaned)


async def generate_output(state: GapFinderState) -> GapFinderState:
    if state.get("abstained"):
        state["output"] = {
            "answer": "Not covered in your uploaded material.",
            "citations": [],
        } if state["task"] == "explain_topic" else {"questions": []}
        state["rag_inspector"]["generation"] = {"model": "none", "structured_output": state["output"]}
        return state

    chunks = state["retrieved_chunks"]
    payload = "\n\n".join(
        f"[chunk_id={chunk['chunk_id']} | {chunk['source_file']} p.{chunk['page_number']}]\n{chunk['content']}"
        for chunk in chunks
    )
    if state["task"] == "generate_quiz":
        prompt = (
            f"Create 4 multiple-choice diagnostic questions for topic '{state['topic_name']}'. "
            "Use only the supplied chunks. Return strict JSON with key questions, each containing "
            "question, options (A-D), correct_option (A-D), explanation, and chunk_id from supplied tags."
        )
    else:
        prompt = (
            f"Answer this question about topic '{state['topic_name']}': {state['question']}. "
            "Use only the supplied chunks. Return strict JSON with answer and citations, where "
            "citations is a list of exact chunk_id strings."
        )

    output: Any
    if settings.GEMINI_API_KEY and "REPLACE" not in settings.GEMINI_API_KEY:
        genai.configure(api_key=settings.GEMINI_API_KEY)
        model = genai.GenerativeModel(settings.GEMINI_MODEL)
        response = model.generate_content(prompt + "\n\nRETRIEVED CHUNKS:\n" + payload)
        try:
            output = parse_json(response.text)
        except Exception:
            output = {"questions": []} if state["task"] == "generate_quiz" else {"answer": "Unable to ground a response.", "citations": []}
    else:
        chunk = chunks[0]
        if state["task"] == "generate_quiz":
            content = chunk["content"]
            output = {"questions": [{
                "question": f"Which concept is covered in the section '{chunk['section_title'] or 'this section'}'?",
                "options": {"A": content[:100], "B": "A unrelated concept", "C": "A second unrelated concept", "D": "A third unrelated concept"},
                "correct_option": "A",
                "explanation": "This answer is taken directly from the retrieved source chunk.",
                "chunk_id": chunk["chunk_id"],
            }]}
        else:
            output = {"answer": chunks[0]["content"][:1200], "citations": [chunks[0]["chunk_id"]]}
    if state["task"] == "generate_quiz":
        output = QuizBatchOutput.model_validate(output).model_dump()
    else:
        output = ExplainOutput.model_validate(output).model_dump()
    state["output"] = output
    state["rag_inspector"]["generation"] = {
        "model": settings.GEMINI_MODEL,
        "structured_output": output,
    }
    return state


async def verify_citations(state: GapFinderState) -> GapFinderState:
    valid = {chunk["chunk_id"] for chunk in state["retrieved_chunks"]}
    output = state.get("output")
    citations: list[str] = []
    if isinstance(output, dict):
        if state["task"] == "generate_quiz":
            for question in output.get("questions", []):
                if question.get("chunk_id"):
                    citations.append(question["chunk_id"])
        else:
            citations.extend(output.get("citations", []))
    invalid = [citation for citation in citations if citation not in valid]
    missing_citations = (
        state["task"] == "explain_topic"
        and isinstance(output, dict)
        and isinstance(output.get("answer"), str)
        and bool(output["answer"].strip())
        and not citations
    )
    state["rag_inspector"]["verification"] = {
        "valid_chunk_ids": sorted(valid),
        "verified_citations": [citation for citation in citations if citation in valid],
        "invalid_citations": invalid,
        "hallucination_count": len(invalid),
        "missing_citations": missing_citations,
        "retry_count": state.get("citation_retries", 0),
    }
    should_retry = (bool(invalid) or missing_citations) and state.get("citation_retries", 0) < MAX_CITATION_RETRIES
    state["retry_generation"] = should_retry
    if should_retry:
        state["citation_retries"] = state.get("citation_retries", 0) + 1
    elif (invalid or missing_citations) and isinstance(output, dict):
        if state["task"] == "generate_quiz":
            output["questions"] = [
                question
                for question in output.get("questions", [])
                if question.get("chunk_id") in valid
            ]
        else:
            output["answer"] = "Unable to provide a response with verified citations from your uploaded material."
            output["citations"] = []

    chunk_by_id = {chunk["chunk_id"]: chunk for chunk in state["retrieved_chunks"]}
    if state["task"] == "generate_quiz" and isinstance(output, dict):
        for question in output.get("questions", []):
            chunk = chunk_by_id.get(question.get("chunk_id"))
            question["citation"] = {
                "source_file": chunk["source_file"] if chunk else "Unknown",
                "page_number": chunk["page_number"] if chunk else None,
                "section_title": chunk["section_title"] if chunk else "",
            } if chunk else None
            question["topic_id"] = state.get("topic_id")
    elif state["task"] == "explain_topic" and isinstance(output, dict):
        hydrated = []
        for chunk_id in output.get("citations", []):
            chunk = chunk_by_id.get(chunk_id)
            if chunk:
                hydrated.append({
                    "chunk_id": chunk_id,
                    "source_file": chunk["source_file"],
                    "page_number": chunk["page_number"],
                    "section_title": chunk["section_title"],
                    "text": chunk["content"],
                })
        output["hydrated_citations"] = hydrated
    return state


def build_gapfinder_graph():
    try:
        from langgraph.graph import END, StateGraph
    except ImportError:
        return None

    graph = StateGraph(GapFinderState)
    graph.add_node("retrieve_chunks", retrieve_chunks)
    graph.add_node("generate_output", generate_output)
    graph.add_node("verify_citations", verify_citations)
    graph.set_entry_point("retrieve_chunks")
    graph.add_edge("retrieve_chunks", "generate_output")
    graph.add_edge("generate_output", "verify_citations")
    graph.add_conditional_edges(
        "verify_citations",
        citation_retry_route,
        {"retry": "generate_output", "done": END},
    )
    return graph.compile()
