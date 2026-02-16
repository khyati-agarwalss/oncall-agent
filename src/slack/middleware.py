"""
Slack middleware for rate limiting and error handling.

RATE LIMITING:
When a user rapidly @mentions the bot (double-click, Slack retry, etc.),
we don't want to fire 3 expensive OpenAI calls. This middleware debounces
rapid mentions from the same user within a short window.

ERROR BOUNDARY:
If the agent crashes with an unexpected error, this middleware ensures
the user always gets a response (even if it's "something went wrong")
instead of a silent failure.
"""

import time
from collections import defaultdict

import structlog

logger = structlog.get_logger()

# Simple in-memory rate limiter.
# In production with multiple pods, use Redis. For a solo project, this is fine.
_last_request: dict[str, float] = defaultdict(float)

# Minimum seconds between requests from the same user
RATE_LIMIT_SECONDS = 3.0


def is_rate_limited(user_id: str) -> bool:
    """
    Check if a user has sent a request too recently.

    Returns True if the user should be rate-limited (request ignored).
    Updates the timestamp if the request is allowed.
    """
    now = time.monotonic()
    last = _last_request[user_id]

    if now - last < RATE_LIMIT_SECONDS:
        logger.info("rate_limited", user_id=user_id, seconds_since_last=now - last)
        return True

    _last_request[user_id] = now
    return False
