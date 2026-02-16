"""
Slack Bolt async application instance.

Slack Bolt is Slack's official Python framework. It handles:
- Verifying request signatures (prevents spoofed events)
- Automatic acknowledgment of events within 3 seconds (Slack requirement)
- Retry logic for failed event deliveries
- OAuth token management

We create a single AsyncApp instance here and import it wherever
we need to register handlers or interact with Slack.

TWO MODES OF OPERATION:
1. Socket Mode (local dev): Connects via WebSocket. No public URL needed.
   Requires SLACK_APP_TOKEN (xapp-...) in addition to SLACK_BOT_TOKEN.

2. Events API (production): Slack sends HTTP POST to your server.
   Requires a public URL and SLACK_SIGNING_SECRET for verification.
   We mount this as a FastAPI route in main.py.
"""

from slack_bolt.async_app import AsyncApp

from src.config import settings

slack_app = AsyncApp(
    token=settings.SLACK_BOT_TOKEN,
    signing_secret=settings.SLACK_SIGNING_SECRET if not settings.SLACK_SOCKET_MODE else None,
)
