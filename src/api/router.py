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

router = APIRouter(prefix="/api", tags=["api"])


class IngestRequest(BaseModel):
    """Request body for the ingest endpoint."""
    path: str  # file or directory path to ingest


class IngestResponse(BaseModel):
    """Response from the ingest endpoint."""
    documents_ingested: int
    titles: list[str]


@router.post("/ingest", response_model=IngestResponse)
async def ingest(
    request: IngestRequest,
    session: AsyncSession = Depends(get_session),
) -> IngestResponse:
    """
    Ingest a file or directory into the knowledge base.

    Example:
        POST /api/ingest
        {"path": "/app/sample_data/postmortems"}
    """
    target = Path(request.path)

    if target.is_dir():
        docs = await ingest_directory(target, session)
    elif target.is_file():
        docs = [await ingest_file(target, session)]
    else:
        raise ValueError(f"Path not found: {target}")

    return IngestResponse(
        documents_ingested=len(docs),
        titles=[doc.title for doc in docs],
    )
