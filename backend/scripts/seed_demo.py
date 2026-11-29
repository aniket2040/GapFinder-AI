import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, update

from app.api.gapfinder import index_documents, map_pyq, parse_syllabus
from app.core.security import get_password_hash
from app.db.models import (
    Document,
    DocumentChunk,
    PyqQuestion,
    QuizAttempt,
    QuizResponse,
    RevisionPlan,
    Topic,
    TopicMastery,
    User,
)
from app.db.session import AsyncSessionLocal, init_db
from app.models.user import UserOut
from app.services.ingestion import extract_pages


TOPIC_SEED = [
    ("Cell Structure", 0.35, "weak"),
    ("Photosynthesis", 0.45, "weak"),
    ("Human Respiration", 0.68, "medium"),
    ("Genetics", 0.72, "medium"),
    ("Plant Reproduction", 0.88, "strong"),
    ("Ecology", 0.92, "strong"),
]


async def ensure_accounts() -> UserOut:
    async with AsyncSessionLocal() as db:
        teacher = await db.scalar(select(User).where(User.email == "teacher@gapfinder.ai"))
        if not teacher:
            db.add(User(
                email="teacher@gapfinder.ai",
                full_name="Demo Teacher",
                password_hash=get_password_hash("demo123"),
                role="teacher",
                is_verified=True,
            ))
        user = await db.scalar(select(User).where(User.email == "demo@gapfinder.ai"))
        if not user:
            user = User(
                email="demo@gapfinder.ai",
                full_name="Demo Student",
                password_hash=get_password_hash("demo123"),
                role="student",
                is_verified=True,
            )
            db.add(user)
            await db.flush()
        await db.commit()
        await db.refresh(user)
        return UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_verified=user.is_verified,
        )


async def ensure_demo_documents(user: UserOut, root: Path) -> str:
    materials = [
        ("syllabus", "syllabus.txt"),
        ("notes", "notes.txt"),
        ("past_paper", "past_paper.txt"),
    ]
    documents_by_type = {}
    async with AsyncSessionLocal() as db:
        for doc_type, filename in materials:
            path = root / "demo_data" / filename
            if not path.is_file():
                raise FileNotFoundError(f"Required demo material is missing: {path}")
            document = await db.scalar(
                select(Document).where(
                    Document.user_id == user.id,
                    Document.doc_type == doc_type,
                    Document.title == filename,
                )
            )
            if document is None:
                document = Document(
                    user_id=user.id,
                    doc_type=doc_type,
                    title=filename,
                    storage_uri=str(path.resolve()),
                    page_count=len(extract_pages(str(path))),
                )
                db.add(document)
                await db.flush()
            else:
                document.storage_uri = str(path.resolve())
                document.page_count = len(extract_pages(str(path)))
            documents_by_type[doc_type] = document.id
        await db.commit()
    return documents_by_type["syllabus"]


async def migrate_legacy_demo_topics(user_id: str, syllabus_id: str) -> None:
    topic_names = {name for name, _, _ in TOPIC_SEED}
    async with AsyncSessionLocal() as db:
        parsed_topics = (await db.scalars(
            select(Topic).where(
                Topic.user_id == user_id,
                Topic.syllabus_doc_id == syllabus_id,
                Topic.level == 2,
            )
        )).all()
        parsed_by_name = {topic.name.casefold(): topic for topic in parsed_topics}
        legacy_topics = (await db.scalars(
            select(Topic).where(
                Topic.user_id == user_id,
                Topic.syllabus_doc_id.is_(None),
                Topic.level == 2,
                Topic.name.in_(topic_names),
            )
        )).all()
        for old_topic in legacy_topics:
            replacement = parsed_by_name.get(old_topic.name.casefold())
            if replacement is None:
                continue
            for model in (DocumentChunk, QuizResponse, TopicMastery, PyqQuestion):
                await db.execute(
                    update(model)
                    .where(model.topic_id == old_topic.id)
                    .values(topic_id=replacement.id)
                )
            await db.execute(
                update(Topic)
                .where(Topic.parent_id == old_topic.id)
                .values(parent_id=replacement.id)
            )
            await db.delete(old_topic)
        await db.commit()


async def seed_attempt_and_plan(user_id: str, syllabus_id: str) -> None:
    async with AsyncSessionLocal() as db:
        topics = (await db.scalars(
            select(Topic).where(
                Topic.user_id == user_id,
                Topic.syllabus_doc_id == syllabus_id,
                Topic.level == 2,
            )
        )).all()
        topics_by_name = {topic.name: topic for topic in topics}
        ordered_topics = []
        for name, accuracy, status in TOPIC_SEED:
            topic = topics_by_name.get(name)
            if topic is None:
                continue
            ordered_topics.append((topic, accuracy, status))

        attempt_one = await db.scalar(select(QuizAttempt).where(
            QuizAttempt.user_id == user_id,
            QuizAttempt.attempt_number == 1,
        ))
        if not attempt_one:
            db.add(QuizAttempt(
                user_id=user_id,
                mode="diagnostic",
                attempt_number=1,
                overall_score=0.67,
            ))
            for topic, accuracy, status in ordered_topics:
                db.add(TopicMastery(
                    user_id=user_id,
                    topic_id=topic.id,
                    attempt_number=1,
                    accuracy=accuracy,
                    status=status,
                    diagnostic_reason=(
                        f"Missed key questions on {topic.name}; "
                        "review the cited notes sections before re-testing."
                    ),
                    priority_score=(1 - accuracy) * topic.exam_weight,
                ))

        plan_one = await db.scalar(select(RevisionPlan).where(
            RevisionPlan.user_id == user_id,
            RevisionPlan.version == 1,
        ))
        chunk_rows = (await db.execute(
            select(DocumentChunk, Document.title)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.user_id == user_id,
                DocumentChunk.doc_type == "notes",
                DocumentChunk.topic_id.in_([topic.id for topic, _, _ in ordered_topics]),
            )
        )).all()
        refs_by_topic = {}
        for chunk, source_file in chunk_rows:
            refs_by_topic.setdefault(chunk.topic_id, []).append({
                "source_file": source_file,
                "page_number": chunk.page_number,
                "section_title": chunk.section_title,
            })

        def plan_topic(topic, status, allocated_hours):
            return {
                "topic_id": topic.id,
                "topic_name": topic.name,
                "status": status,
                "allocated_hours": allocated_hours,
                "source_refs": refs_by_topic.get(topic.id, [])[:4],
            }

        plan_days = []
        for day in range(1, 6):
            if day <= 2:
                selected = ordered_topics[:2]
                allocation = 1.0
            else:
                selected = ordered_topics[2:]
                allocation = 0.5
            plan_days.append({
                "day": day,
                "hours": 2.0,
                "topics": [
                    plan_topic(topic, status, allocation)
                    for topic, _, status in selected
                ],
            })
        plan_json = {"days": plan_days, "auto_updated": False}
        if not plan_one:
            db.add(RevisionPlan(
                user_id=user_id,
                version=1,
                available_days=5,
                hours_per_day=2.0,
                plan_json=plan_json,
                change_summary="Initial plan created from the pre-seeded diagnostic attempt.",
            ))
        elif plan_one.version == 1 and not all(
            topic.get("topic_id") and "source_refs" in topic
            for day in (plan_one.plan_json or {}).get("days", [])
            for topic in day.get("topics", [])
        ):
            plan_one.plan_json = plan_json
        await db.commit()


async def seed() -> None:
    await init_db()
    root = Path(__file__).resolve().parents[2]
    user = await ensure_accounts()
    syllabus_id = await ensure_demo_documents(user, root)
    await index_documents(user)
    await parse_syllabus(user)
    await migrate_legacy_demo_topics(user.id, syllabus_id)
    await map_pyq(user)
    await seed_attempt_and_plan(user.id, syllabus_id)
    print("Seeded demo@gapfinder.ai / demo123 and teacher@gapfinder.ai / demo123")


if __name__ == "__main__":
    asyncio.run(seed())
