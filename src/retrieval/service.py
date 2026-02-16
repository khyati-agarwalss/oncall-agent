"""
Retrieval service — searches the knowledge base for relevant chunks.

THE RETRIEVAL FLOW:
1. Embed the user's query using the same model we used for ingestion
   (text-embedding-3-small). This ensures query and document vectors
   live in the same embedding space.

2. Search Pinecone for the top-K most similar vectors. Pinecone uses
   cosine similarity — vectors pointing in the same direction score ~1.0,
   orthogonal vectors score ~0.0.

3. Optionally filter by metadata (doc_type, service) BEFORE similarity
   comparison. This is faster than filtering after retrieval.

4. Hydrate the full chunk text from Postgres. Pinecone only stores
   small metadata; the actual text lives in our database.

5. Return ranked results with scores, text, and source information.
"""

from dataclasses import dataclass

from pinecone import Pinecone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.db.models import Chunk, Document
from src.ingestion.embedder import embed_query
from src.retrieval.filters import build_pinecone_filter

# Initialize Pinecone client
_pc = Pinecone(api_key=settings.PINECONE_API_KEY)
_index = _pc.Index(settings.PINECONE_INDEX_NAME)


@dataclass
class RetrievalResult:
    """A single search result with full context."""
    chunk_id: str
    content: str
    score: float  # cosine similarity, 0.0 to 1.0
    document_title: str
    doc_type: str
    service: str
    source_url: str | None
    chunk_index: int


async def search(
    query: str,
    session: AsyncSession,
    top_k: int = 10,
    doc_type: str | None = None,
    service: str | None = None,
    score_threshold: float = 0.3,
) -> list[RetrievalResult]:
    """
    Search the knowledge base for chunks relevant to the query.

    Args:
        query: Natural language question from the user
        session: Database session for hydrating chunk text
        top_k: Number of results to return (default 10)
        doc_type: Optional filter — only search postmortems, runbooks, etc.
        service: Optional filter — only search docs for a specific service
        score_threshold: Minimum similarity score to include (filters noise)

    Returns:
        List of RetrievalResult sorted by relevance (highest score first)
    """
    # Step 1: Embed the query
    query_vector = await embed_query(query)

    # Step 2: Build metadata filter (if any)
    metadata_filter = build_pinecone_filter(doc_type=doc_type, service=service)

    # Step 3: Query Pinecone
    pinecone_results = _index.query(
        vector=query_vector,
        top_k=top_k,
        include_metadata=True,
        filter=metadata_filter if metadata_filter else None,
    )

    if not pinecone_results.matches:
        return []

    # Step 4: Filter by score threshold
    matches = [m for m in pinecone_results.matches if m.score >= score_threshold]

    if not matches:
        return []

    # Step 5: Hydrate full text from Postgres
    pinecone_ids = [m.id for m in matches]
    score_map = {m.id: m.score for m in matches}
    metadata_map = {m.id: m.metadata for m in matches}

    # Query Postgres for chunk text + document info in one query
    stmt = (
        select(Chunk, Document)
        .join(Document, Chunk.document_id == Document.id)
        .where(Chunk.pinecone_id.in_(pinecone_ids))
    )
    result = await session.execute(stmt)
    rows = result.all()

    # Step 6: Build results, preserving Pinecone's relevance ranking
    results: list[RetrievalResult] = []
    for chunk, doc in rows:
        meta = metadata_map.get(chunk.pinecone_id, {})
        results.append(RetrievalResult(
            chunk_id=chunk.pinecone_id,
            content=chunk.content,
            score=score_map.get(chunk.pinecone_id, 0.0),
            document_title=doc.title,
            doc_type=meta.get("doc_type", doc.doc_type.value),
            service=meta.get("service", "unknown"),
            source_url=doc.source_url,
            chunk_index=chunk.chunk_index,
        ))

    # Sort by score descending (most relevant first)
    results.sort(key=lambda r: r.score, reverse=True)
    return results
