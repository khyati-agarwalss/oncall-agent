"""
ARQ background worker for async task processing.

WHY A BACKGROUND WORKER:
Document ingestion is slow — parsing, chunking, and embedding a single
postmortem takes 5-15 seconds (mostly waiting on OpenAI's embedding API).
If we did this in the HTTP request handler, the user would wait 15 seconds
staring at a spinner.

Instead, the API endpoint enqueues a job and returns immediately.
The ARQ worker picks it up and processes it in the background.

ARQ vs CELERY (portfolio talking point):
- ARQ is async-native (uses asyncio, not threads) — perfect match for our async stack
- ARQ uses Redis directly (no separate broker config like RabbitMQ)
- ARQ is ~500 lines of code vs Celery's ~30,000 — much simpler to debug
- For a solo project, ARQ is the right choice. Celery is for large teams.

HOW IT WORKS:
1. API endpoint calls: await arq_pool.enqueue_job("ingest_file", file_path)
2. ARQ stores the job in Redis
3. This worker polls Redis, picks up the job, runs ingest_file()
4. Result/error is stored back in Redis
"""

import logging
from pathlib import Path

from arq import cron
from arq.connections import RedisSettings

from src.config import settings

logger = logging.getLogger(__name__)


def _parse_redis_url(url: str) -> RedisSettings:
    """Parse a redis:// URL into ARQ's RedisSettings."""
    # redis://localhost:6379/0 → host=localhost, port=6379, database=0
    from urllib.parse import urlparse
    parsed = urlparse(url)
    return RedisSettings(
        host=parsed.hostname or "localhost",
        port=parsed.port or 6379,
        database=int(parsed.path.lstrip("/") or "0"),
    )


async def ingest_file_task(ctx: dict, file_path: str) -> dict:
    """
    Background task: ingest a single file into the knowledge base.

    Args:
        ctx: ARQ context (contains the Redis connection)
        file_path: Absolute path to the file to ingest

    Returns:
        Dict with ingestion results (title, chunk_count)
    """
    from src.db.session import async_session
    from src.ingestion.service import ingest_file

    logger.info(f"Starting ingestion of {file_path}")

    async with async_session() as session:
        async with session.begin():
            doc = await ingest_file(Path(file_path), session)

    logger.info(f"Ingested '{doc.title}' — {doc.chunk_count} chunks")
    return {"title": doc.title, "chunk_count": doc.chunk_count}


async def ingest_directory_task(ctx: dict, dir_path: str) -> dict:
    """
    Background task: ingest all supported files in a directory.

    Args:
        ctx: ARQ context
        dir_path: Absolute path to the directory

    Returns:
        Dict with count and titles of ingested documents
    """
    from src.db.session import async_session
    from src.ingestion.service import ingest_directory

    logger.info(f"Starting directory ingestion of {dir_path}")

    async with async_session() as session:
        async with session.begin():
            docs = await ingest_directory(Path(dir_path), session)

    titles = [doc.title for doc in docs]
    logger.info(f"Ingested {len(docs)} documents from {dir_path}")
    return {"documents_ingested": len(docs), "titles": titles}


class WorkerSettings:
    """
    ARQ worker configuration.

    ARQ discovers this class automatically when you run:
        arq src.tasks.worker.WorkerSettings
    """
    functions = [ingest_file_task, ingest_directory_task]
    redis_settings = _parse_redis_url(settings.REDIS_URL)

    # Worker behavior
    max_jobs = 5            # max concurrent jobs
    job_timeout = 300       # 5 minutes per job (embedding can be slow)
    max_tries = 2           # retry once on failure
    health_check_interval = 30
