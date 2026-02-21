"""
Slack event handlers — connects Slack events to the agent.

HOW SLACK EVENTS WORK:
1. A user @mentions the bot: "@OnCallBot why is payments returning 503s?"
2. Slack sends an `app_mention` event to our app
3. We MUST acknowledge the event within 3 seconds (Slack requirement)
   — Bolt handles this automatically via `ack()`
4. We post a "thinking..." message immediately (instant feedback)
5. We run the agent loop (5-15 seconds)
6. We UPDATE the thinking message with the real answer

WHY UPDATE INSTEAD OF NEW MESSAGE:
- Posting a new message creates noise in the channel
- Updating the thinking message keeps the conversation clean
- The user sees the placeholder transform into the answer

HANDLER REGISTRATION:
Handlers are registered by importing this module. The @slack_app.event()
decorator registers the function as a listener. We import this module
in main.py during startup.
"""

import re
import time

import structlog

from src.db.session import async_session
from src.slack.formatters import (
    SourceCitation,
    format_answer,
    format_error_message,
    format_thinking_message,
)
from src.observability.metrics import (
    OPENAI_TOKENS_TOTAL,
    QUERIES_TOTAL,
    QUERY_DURATION,
    RETRIEVAL_CHUNKS,
)
from src.slack.middleware import is_rate_limited
from src.slack_app import slack_app

logger = structlog.get_logger()


def _strip_mention(text: str) -> str:
    """
    Remove the @bot mention from the message text.

    Slack sends mentions as <@U12345BOT_ID>, which we need to strip
    to get the actual question.
    """
    return re.sub(r"<@[A-Za-z0-9]+>\s*", "", text).strip()


@slack_app.event("app_mention")
async def handle_mention(event: dict, say: callable, client: object) -> None:
    """
    Handle @mention events — the primary way users interact with the bot.

    Flow:
    1. Post "thinking" placeholder
    2. Run the agent (Phase 6 will replace the stub below)
    3. Update placeholder with the real answer
    4. Log the interaction
    """
    question = _strip_mention(event.get("text", ""))
    channel = event["channel"]
    thread_ts = event.get("thread_ts", event["ts"])
    user_id = event["user"]
    start_time = time.monotonic()

    # Rate limit: debounce rapid duplicate mentions from the same user
    if is_rate_limited(user_id):
        await say(
            text="Please wait a moment before asking another question.",
            thread_ts=thread_ts,
        )
        return

    logger.info("query_received", user_id=user_id, channel=channel, question=question[:100])

    if not question:
        await say(
            text="Please ask me a question! For example: `@OnCallBot why is payments returning 503s?`",
            thread_ts=thread_ts,
        )
        return

    # Step 1: Post thinking message immediately (instant feedback)
    thinking = await client.chat_postMessage(  # type: ignore[union-attr]
        channel=channel,
        thread_ts=thread_ts,
        text="Searching knowledge base...",
        blocks=format_thinking_message(),
    )

    try:
        # Step 2: Run the agent
        # Import here to avoid circular imports (agent depends on retrieval, etc.)
        from src.agent.orchestrator import AgentOrchestrator

        async with async_session() as session:
            async with session.begin():
                orchestrator = AgentOrchestrator(session=session)
                result = await orchestrator.run(
                    question=question,
                    user_id=user_id,
                    channel_id=channel,
                    thread_ts=thread_ts,
                )

        # Step 3: Format and update the thinking message with the real answer
        elapsed = time.monotonic() - start_time

        sources = [
            SourceCitation(
                index=i + 1,
                title=chunk.document_title,
                doc_type=chunk.doc_type,
                score=chunk.score,
                service=chunk.service,
            )
            for i, chunk in enumerate(result.sources[:5])  # show top 5 sources
        ]

        formatted = format_answer(
            answer_text=result.answer,
            sources=sources,
            latency_seconds=elapsed,
            model=result.model_used,
            chunks_retrieved=len(result.sources),
        )

        await client.chat_update(  # type: ignore[union-attr]
            channel=channel,
            ts=thinking["ts"],
            text=formatted.plain_text,
            blocks=formatted.blocks,
        )

        # Record Prometheus metrics
        QUERIES_TOTAL.labels(status="success").inc()
        QUERY_DURATION.observe(elapsed)
        RETRIEVAL_CHUNKS.observe(len(result.sources))
        OPENAI_TOKENS_TOTAL.labels(model=result.model_used).inc(result.total_tokens)

        logger.info(
            "query_answered",
            user_id=user_id,
            latency_seconds=round(elapsed, 2),
            chunks_retrieved=len(result.sources),
            total_tokens=result.total_tokens,
        )

    except Exception as e:
        QUERIES_TOTAL.labels(status="error").inc()
        logger.error("query_failed", user_id=user_id, error=str(e), exc_info=True)
        # Update thinking message with error — user always gets a response
        try:
            await client.chat_update(  # type: ignore[union-attr]
                channel=channel,
                ts=thinking["ts"],
                text=f"Error: {e}",
                blocks=format_error_message(str(e)),
            )
        except Exception as update_err:
            logger.error("failed_to_update_error_message", error=str(update_err))
