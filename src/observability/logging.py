"""
Structured logging configuration using structlog.

WHY STRUCTLOG (portfolio talking point):
Standard Python logging produces unstructured text:
    INFO:src.agent:Processing question from user U123

structlog produces JSON with searchable fields:
    {"event": "processing_question", "user_id": "U123", "service": "payments", "timestamp": "..."}

In production, these JSON logs are ingested by tools like Datadog, Loki, or
CloudWatch, where you can query: "show me all logs where latency_ms > 5000".

CONFIGURATION:
- In development (DEBUG=true): pretty-printed, colored console output
- In production (DEBUG=false): JSON output, one line per log entry
"""

import logging
import sys

import structlog


def setup_logging(debug: bool = False) -> None:
    """
    Configure structlog for the entire application.

    Call this once at startup (in main.py lifespan).
    After this, use structlog.get_logger() anywhere:

        import structlog
        logger = structlog.get_logger()
        logger.info("query_processed", user_id="U123", latency_ms=3200)
    """
    # Shared processors — these run on every log entry
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,   # merge context from async tasks
        structlog.stdlib.add_log_level,             # adds "level": "info"
        structlog.stdlib.add_logger_name,           # adds "logger": "src.agent"
        structlog.processors.TimeStamper(fmt="iso"),  # adds ISO timestamp
        structlog.processors.StackInfoRenderer(),   # adds stack traces for errors
        structlog.processors.UnicodeDecoder(),      # handle encoding edge cases
    ]

    if debug:
        # Development: pretty-printed, colored output
        renderer = structlog.dev.ConsoleRenderer()
    else:
        # Production: JSON, one line per entry (for log aggregation)
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Also configure standard library logging (used by uvicorn, sqlalchemy, etc.)
    formatter = structlog.stdlib.ProcessorFormatter(
        processor=renderer,
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.DEBUG if debug else logging.INFO)

    # Quiet down noisy libraries
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)
