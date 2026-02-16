"""
FastAPI application factory.

The `lifespan` context manager handles startup/shutdown:
- Startup: connect Slack (Socket Mode or Events API), register handlers
- Shutdown: close connections gracefully

TWO SLACK MODES (configured via SLACK_SOCKET_MODE env var):

1. Socket Mode (SLACK_SOCKET_MODE=true) — for local development
   - Connects to Slack via WebSocket
   - No public URL or ngrok needed
   - Requires SLACK_APP_TOKEN (xapp-...)

2. Events API (SLACK_SOCKET_MODE=false) — for production
   - Slack sends HTTP POST to /slack/events
   - Requires a public URL and SLACK_SIGNING_SECRET
   - We mount the Bolt handler as a FastAPI route
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request

import structlog

from src.api.router import router as api_router
from src.config import settings
from src.observability.logging import setup_logging
from src.observability.metrics import create_metrics_app

# Import handlers module to register @slack_app.event() listeners.
# This import has a side effect: the decorators in handlers.py run,
# which tells slack_app "when you see an app_mention event, call handle_mention()".
import src.slack.handlers  # noqa: F401
from src.slack_app import slack_app

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # === STARTUP ===
    setup_logging(debug=settings.DEBUG)
    logger.info("app_starting", debug=settings.DEBUG, socket_mode=settings.SLACK_SOCKET_MODE)

    handler = None

    if settings.SLACK_SOCKET_MODE:
        # Socket Mode: connect via WebSocket (no public URL needed)
        from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler

        handler = AsyncSocketModeHandler(slack_app, settings.SLACK_APP_TOKEN)
        await handler.connect_async()
        logger.info("slack_connected", mode="socket_mode")

    logger.info("app_started")
    yield

    # === SHUTDOWN ===
    if handler:
        await handler.close_async()
    logger.info("app_stopped")


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    lifespan=lifespan,
)

# Register REST API routes (/api/ingest, /api/search, /health)
app.include_router(api_router)

# Prometheus metrics endpoint — scraped by monitoring systems
# GET http://localhost:8000/metrics
app.mount("/metrics", create_metrics_app())

# Production Events API route — only used when SLACK_SOCKET_MODE=false.
# Slack sends event payloads here as HTTP POST requests.
if not settings.SLACK_SOCKET_MODE:
    from slack_bolt.adapter.fastapi.async_handler import AsyncSlackRequestHandler

    _slack_handler = AsyncSlackRequestHandler(slack_app)

    @app.post("/slack/events")
    async def slack_events(req: Request):  # type: ignore[no-untyped-def]
        """Receive Slack events via HTTP (production mode)."""
        return await _slack_handler.handle(req)


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "healthy"}
