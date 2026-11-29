from typing import Any, List, Literal, TypedDict
from pydantic import BaseModel, Field


class CitationMetadata(BaseModel):
    source_file: str
    page_number: int | None
    section_title: str


class RetrievedChunk(BaseModel):
    chunk_id: str
    content: str
    source_file: str
    page_number: int | None
    section_title: str
    similarity: float


class GeneratedQuestion(BaseModel):
    question: str
    options: dict[str, str]
    correct_option: str
    explanation: str
    chunk_id: str
    citation: CitationMetadata | None = None
    topic_id: str | None = None
    topic_name: str | None = None


class GapFinderState(TypedDict, total=False):
    task: Literal["generate_quiz", "explain_topic"]
    user_id: str
    topic_id: str
    topic_name: str
    question: str
    retrieved_chunks: List[dict[str, Any]]
    abstained: bool
    output: Any
    rag_inspector: dict[str, Any]
    citation_retries: int
    retry_generation: bool


class QuizBatchOutput(BaseModel):
    questions: List[GeneratedQuestion] = Field(default_factory=list)


class ExplainOutput(BaseModel):
    answer: str
    citations: List[str] = Field(default_factory=list)
    hydrated_citations: List[RetrievedChunk] = Field(default_factory=list)
