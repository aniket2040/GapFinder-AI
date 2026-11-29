from pathlib import Path
from typing import Literal

import fitz
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import delete, select

from app.api.deps import get_current_user
from app.db.models import Document, DocumentChunk
from app.db.session import AsyncSessionLocal
from app.models.user import UserOut

router = APIRouter()
ALLOWED_TYPES = {".pdf", ".txt"}


@router.post("/upload")
async def upload_document(
    doc_type: Literal["syllabus", "notes", "past_paper"] = Form(...),
    file: UploadFile = File(...),
    current_user: UserOut = Depends(get_current_user),
):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="Only PDF and TXT files are supported")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    upload_dir = Path("uploads") / current_user.id
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{doc_type}_{file.filename}"
    storage_uri = upload_dir / safe_name
    storage_uri.write_bytes(content)

    page_count = 0
    if suffix == ".pdf":
        with fitz.open(stream=content, filetype="pdf") as pdf:
            page_count = pdf.page_count
    elif suffix == ".txt":
        page_count = content.count(b"\f") + content.count(b"\\f") + 1

    async with AsyncSessionLocal() as db:
        document = Document(
            user_id=current_user.id,
            doc_type=doc_type,
            title=file.filename or safe_name,
            storage_uri=str(storage_uri),
            page_count=page_count,
        )
        db.add(document)
        await db.commit()
        await db.refresh(document)
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    return {
        "id": document.id,
        "filename": document.title,
        "original_name": document.title,
        "doc_type": document.doc_type,
        "file_type": file.content_type or "application/octet-stream",
        "size_bytes": len(content),
        "page_count": page_count,
        "chunk_count": 0,
        "created_at": document.created_at,
        "storage_uri": document.storage_uri,
    }


@router.get("/")
async def list_documents(current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        documents = (await db.scalars(select(Document).where(Document.user_id == current_user.id).order_by(Document.created_at.desc()))).all()
    return [
        {
            "id": document.id,
            "filename": document.title,
            "original_name": document.title,
            "doc_type": document.doc_type,
            "file_type": "application/pdf",
            "size_bytes": Path(document.storage_uri).stat().st_size if Path(document.storage_uri).exists() else 0,
            "page_count": document.page_count,
            "chunk_count": document.chunk_count,
            "created_at": document.created_at,
        }
        for document in documents
    ]


@router.delete("/{document_id}")
async def delete_document(document_id: str, current_user: UserOut = Depends(get_current_user)):
    async with AsyncSessionLocal() as db:
        document = await db.scalar(select(Document).where(Document.id == document_id, Document.user_id == current_user.id))
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        await db.delete(document)
        await db.commit()
    try:
        Path(document.storage_uri).unlink(missing_ok=True)
    except OSError:
        pass
    return {"message": "Document deleted"}
