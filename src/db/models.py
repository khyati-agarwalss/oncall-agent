"""
Database models using SQLAlchemy 2.0 declarative style.

The `Mapped[type]` syntax replaces the old `Column(Type)` pattern.
It gives you:
- Full type checking in your IDE (hover over doc.title → str)
- Cleaner syntax
- Works seamlessly with mypy

Three tables:
1. documents — source docs (postmortems, runbooks, etc.)
2. chunks — text chunks that map 1:1 to Pinecone vectors
3. query_logs — audit trail of every Q&A interaction
"""

import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for all models. Alembic uses this to auto-detect tables."""
    pass


class DocType(str, enum.Enum):
    """The type of source document. Using str mixin so it serializes to JSON cleanly."""
    POSTMORTEM = "postmortem"
    RUNBOOK = "runbook"
    SLACK_THREAD = "slack_thread"
    WIKI = "wiki"


class Document(Base):
    """
    A source document that was ingested into the knowledge base.

    One Document has many Chunks. When you ingest a 2000-word postmortem,
    it becomes ~5 Chunks of ~400 tokens each.
    """
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[DocType] = mapped_column(SAEnum(DocType), nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)

    # Relationship: doc.chunks gives you all Chunk objects for this document
    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Document {self.title!r} ({self.doc_type.value})>"


class Chunk(Base):
    """
    A chunk of text from a Document, corresponding to one vector in Pinecone.

    Why store chunks in Postgres AND Pinecone?
    - Pinecone stores the vector (for similarity search) + small metadata
    - Postgres stores the full text (Pinecone metadata has size limits)
    - On retrieval: Pinecone returns IDs → we hydrate full text from Postgres
    """
    __tablename__ = "chunks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    pinecone_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)

    document: Mapped["Document"] = relationship(back_populates="chunks")

    def __repr__(self) -> str:
        return f"<Chunk {self.pinecone_id} ({self.token_count} tokens)>"


class QueryLog(Base):
    """
    Audit log of every question asked and answer generated.

    This is a portfolio differentiator: it shows you think about
    observability and continuous improvement, not just shipping v1.
    You can later analyze these logs to:
    - Find common questions (improve your knowledge base)
    - Measure answer quality (add thumbs up/down feedback)
    - Track costs (total_tokens × price per token)
    """
    __tablename__ = "query_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    slack_user_id: Mapped[str] = mapped_column(Text, nullable=False)
    slack_channel_id: Mapped[str] = mapped_column(Text, nullable=False)
    slack_thread_ts: Mapped[str | None] = mapped_column(Text, nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    decomposed_queries: Mapped[list] = mapped_column(JSON, default=list)
    retrieved_chunk_ids: Mapped[list] = mapped_column(JSON, default=list)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[str] = mapped_column(Text, default="gpt-4o")
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )
