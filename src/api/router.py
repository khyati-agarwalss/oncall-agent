"""
API endpoints for ingestion and debugging.

These REST endpoints let you:
1. Trigger document ingestion via HTTP (useful for testing + CI)
2. Search the knowledge base directly (useful for debugging retrieval)

In production, ingestion would be triggered by Slack slash commands
or background schedules. These endpoints are for development convenience.
"""

from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.session import get_session
from src.ingestion.service import ingest_directory, ingest_file
from src.retrieval import service as retrieval_service
from src.tasks.worker import _parse_redis_url
from src.config import settings

router = APIRouter(prefix="/api", tags=["api"])


class IngestRequest(BaseModel):
    """Request body for the ingest endpoint."""
    path: str  # file or directory path to ingest


class IngestResponse(BaseModel):
    """Response from the ingest endpoint."""
    status: str
    message: str


@router.post("/ingest", response_model=IngestResponse)
async def ingest(request: IngestRequest) -> IngestResponse:
    """
    Enqueue a file or directory for background ingestion.

    The actual ingestion happens in the ARQ worker. This endpoint
    returns immediately so the caller doesn't wait for embedding API calls.

    Example:
        POST /api/ingest
        {"path": "/app/sample_data/postmortems"}
    """
    from arq.connections import create_pool

    target = Path(request.path)
    if not target.exists():
        raise ValueError(f"Path not found: {target}")

    pool = await create_pool(_parse_redis_url(settings.REDIS_URL))

    if target.is_dir():
        await pool.enqueue_job("ingest_directory_task", str(target))
        return IngestResponse(status="queued", message=f"Directory ingestion queued: {target}")
    else:
        await pool.enqueue_job("ingest_file_task", str(target))
        return IngestResponse(status="queued", message=f"File ingestion queued: {target}")


@router.post("/ingest/sync")
async def ingest_sync(
    request: IngestRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """
    Synchronous ingestion — waits for completion. Useful for testing
    and small files. For large batches, use /api/ingest (async).
    """
    target = Path(request.path)

    if target.is_dir():
        docs = await ingest_directory(target, session)
    elif target.is_file():
        docs = [await ingest_file(target, session)]
    else:
        raise ValueError(f"Path not found: {target}")

    return {
        "documents_ingested": len(docs),
        "titles": [doc.title for doc in docs],
    }


class SearchRequest(BaseModel):
    """Request body for the search endpoint."""
    query: str
    top_k: int = 5
    doc_type: str | None = None  # filter: postmortem, runbook, slack_thread, wiki
    service: str | None = None   # filter: payments, auth, orders, etc.


class SearchResultItem(BaseModel):
    """A single search result."""
    chunk_id: str
    content: str
    score: float
    document_title: str
    doc_type: str
    service: str


class SearchResponse(BaseModel):
    """Response from the search endpoint."""
    query: str
    results: list[SearchResultItem]
    total: int


@router.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    session: AsyncSession = Depends(get_session),
) -> SearchResponse:
    """
    Search the knowledge base. Useful for debugging retrieval quality.

    Example:
        POST /api/search
        {"query": "payments service 503 errors", "top_k": 5}
    """
    results = await retrieval_service.search(
        query=request.query,
        session=session,
        top_k=request.top_k,
        doc_type=request.doc_type,
        service=request.service,
    )

    return SearchResponse(
        query=request.query,
        results=[
            SearchResultItem(
                chunk_id=r.chunk_id,
                content=r.content,
                score=r.score,
                document_title=r.document_title,
                doc_type=r.doc_type,
                service=r.service,
            )
            for r in results
        ],
        total=len(results),
    )
