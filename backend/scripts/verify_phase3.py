import asyncio
import shutil
import sys
import uuid
from pathlib import Path

import httpx
from sqlalchemy import delete, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.security import create_access_token
from app.db.models import Document, DocumentChunk, PyqQuestion, Topic, User
from app.db.session import AsyncSessionLocal, init_db
from app.main import app


async def main() -> None:
    await init_db()
    user_id = str(uuid.uuid4())
    email = f"phase3-{user_id}@gapfinder.ai"
    async with AsyncSessionLocal() as db:
        user = User(id=user_id, email=email, full_name="Phase 3 Test", role="student")
        db.add(user)
        await db.commit()

    token = create_access_token(subject=user_id)
    headers = {"Authorization": f"Bearer {token}"}
    root = Path(__file__).resolve().parents[2]
    samples = {
        "syllabus": ("syllabus.txt", root / "demo_data" / "syllabus.txt"),
        "notes": ("notes.txt", root / "demo_data" / "notes.txt"),
        "past_paper": ("past_paper.txt", root / "demo_data" / "past_paper.txt"),
    }

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            for doc_type, (filename, path) in samples.items():
                response = await client.post(
                    "/api/v1/documents/upload",
                    headers=headers,
                    data={"doc_type": doc_type},
                    files={"file": (filename, path.read_bytes(), "text/plain")},
                )
                response.raise_for_status()

            indexed = await client.post("/api/v1/gapfinder/index", headers=headers)
            indexed.raise_for_status()
            parsed = await client.post("/api/v1/syllabus/parse", headers=headers)
            if not parsed.is_success:
                raise RuntimeError(f"Syllabus parse failed: {parsed.text}; indexing result: {indexed.text}")
            parsed.raise_for_status()
            first_parse = parsed.json()

            pyq_response = await client.post("/api/v1/pyq/map", headers=headers)
            pyq_response.raise_for_status()
            first_mapping = pyq_response.json()

            topic_response = await client.get("/api/v1/topics/map", headers=headers)
            topic_response.raise_for_status()
            topic_map = topic_response.json()
            assert topic_map["tree"]
            assert first_parse["count"] > 0
            assert first_parse["note_chunks_tagged"] > 0
            assert indexed.json()["chunk_count"] > 0
            assert first_mapping["mapped_questions"] > 0
            assert any(topic["note_chunk_count"] > 0 for topic in topic_map["topics"])
            async with AsyncSessionLocal() as db:
                document_ids = list((await db.scalars(
                    select(Document.id).where(Document.user_id == user_id)
                )).all())
                persisted_pyqs = (await db.scalars(
                    select(PyqQuestion).where(PyqQuestion.document_id.in_(document_ids))
                )).all()
                assert len(persisted_pyqs) == first_mapping["mapped_questions"]
            print({
                "indexed_chunks": indexed.json()["chunk_count"],
                "parsed_topics": first_parse["count"],
                "note_chunks_tagged": first_parse["note_chunks_tagged"],
                "mapped_pyqs": first_mapping["mapped_questions"],
                "topic_map_roots": len(topic_map["tree"]),
            })
    finally:
        async with AsyncSessionLocal() as db:
            document_ids = list((await db.scalars(
                select(Document.id).where(Document.user_id == user_id)
            )).all())
            if document_ids:
                await db.execute(delete(PyqQuestion).where(PyqQuestion.document_id.in_(document_ids)))
            await db.execute(delete(DocumentChunk).where(DocumentChunk.user_id == user_id))
            await db.execute(delete(Topic).where(Topic.user_id == user_id))
            await db.execute(delete(Document).where(Document.user_id == user_id))
            await db.execute(delete(User).where(User.id == user_id))
            await db.commit()
        shutil.rmtree(root / "backend" / "uploads" / user_id, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
