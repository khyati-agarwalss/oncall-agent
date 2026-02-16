"""
FastAPI application factory.

The `lifespan` context manager handles startup/shutdown:
- Startup: connect to DB, start Slack socket, etc.
- Shutdown: close connections gracefully

The /health endpoint is used by Docker healthchecks and load balancers
to verify the app is running.
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI

from src.api.router import router as api_router
from src.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # === STARTUP ===
    # We'll add DB pool init, Slack socket, etc. in later phases
    yield
    # === SHUTDOWN ===
    # We'll add graceful cleanup here later


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    lifespan=lifespan,
)

# Register API routes
app.include_router(api_router)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}
