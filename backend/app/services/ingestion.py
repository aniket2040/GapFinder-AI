import hashlib
import re
from pathlib import Path

import fitz
import google.generativeai as genai

from app.core.config import settings


def heading_hint(text: str) -> str:
    for line in text.splitlines()[:12]:
        line = line.strip()
        if re.match(r"^(Unit|Chapter)\s+\d+", line, re.I) or re.match(r"^\d+\.\d*\s+", line):
            return line[:255]
    return ""


async def embed_text(text: str) -> list[float]:
    if settings.GEMINI_API_KEY and "REPLACE" not in settings.GEMINI_API_KEY:
        genai.configure(api_key=settings.GEMINI_API_KEY)
        response = genai.embed_content(
            model=settings.GEMINI_EMBEDDING_MODEL,
            content=text,
            output_dimensionality=768,
        )
        values = response.get("embedding") if isinstance(response, dict) else getattr(response, "embedding", None)
        if values:
            return list(values)

    # Deterministic offline embedding keeps the app usable without an API key.
    vector = [0.0] * 768
    for index, token in enumerate(re.findall(r"[a-z0-9]+", text.lower())):
        digest = hashlib.sha256(token.encode()).digest()
        position = int.from_bytes(digest[:2], "big") % 768
        vector[position] += 1.0 + (index % 5) * 0.01
    norm = sum(value * value for value in vector) ** 0.5
    return [value / norm for value in vector] if norm else vector


def extract_pages(storage_uri: str) -> list[dict]:
    path = Path(storage_uri)
    if path.suffix.lower() == ".txt":
        text = path.read_text(encoding="utf-8", errors="replace").replace("\\f", "\f")
        return [
            {"page_number": page_number, "section_title": heading_hint(page), "text": page.strip()}
            for page_number, page in enumerate(text.split("\f"), start=1)
            if page.strip()
        ]
    chunks: list[dict] = []
    with fitz.open(path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            text = page.get_text("text").strip()
            if text:
                chunks.append({"page_number": page_number, "section_title": heading_hint(text), "text": text})
    return chunks


def split_text(text: str, target_words: int = 600, overlap_words: int = 100) -> list[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    segments: list[str] = []
    for line in lines:
        words = line.split()
        if len(words) <= target_words:
            segments.append(line)
            continue
        start = 0
        while start < len(words):
            segments.append(" ".join(words[start:start + target_words]))
            start += target_words - overlap_words

    pieces: list[str] = []
    current: list[str] = []
    current_words = 0
    for segment in segments:
        segment_words = len(segment.split())
        if current and current_words + segment_words > target_words:
            pieces.append("\n".join(current))
            overlap: list[str] = []
            overlap_count = 0
            for previous in reversed(current):
                overlap.insert(0, previous)
                overlap_count += len(previous.split())
                if overlap_count >= overlap_words:
                    break
            current = overlap
            current_words = overlap_count
        current.append(segment)
        current_words += segment_words
    if current:
        pieces.append("\n".join(current))
    return pieces
