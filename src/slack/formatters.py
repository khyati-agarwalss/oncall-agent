"""
Slack Block Kit message formatters.

Block Kit is Slack's UI framework for rich messages. Instead of plain text,
you send structured JSON "blocks" that render as formatted cards with
headers, dividers, bullet points, and more.

Block Kit reference: https://api.slack.com/block-kit

Our responses follow this structure:
┌─────────────────────────────────────────┐
│ 🔍 OnCall Knowledge Agent               │  ← Header
├─────────────────────────────────────────┤
│ [The synthesized answer with *bold*     │  ← Answer section
│  and `code` formatting]                 │
├─────────────────────────────────────────┤
│ 📚 Sources                              │  ← Sources header
│ [1] Payments Outage Postmortem (0.92)   │  ← Citation list
│ [2] Payments Service Runbook (0.87)     │
├─────────────────────────────────────────┤
│ ⏱️ 3.2s · gpt-4o · 5 chunks retrieved  │  ← Footer with stats
└─────────────────────────────────────────┘
"""

from dataclasses import dataclass


@dataclass
class SourceCitation:
    """A single source referenced in the answer."""
    index: int  # [1], [2], etc.
    title: str
    doc_type: str
    score: float
    service: str


@dataclass
class FormattedAnswer:
    """A fully formatted response ready to send to Slack."""
    plain_text: str  # fallback for notifications and non-Block-Kit clients
    blocks: list[dict]  # Block Kit JSON


def format_answer(
    answer_text: str,
    sources: list[SourceCitation],
    latency_seconds: float,
    model: str = "gpt-4o",
    chunks_retrieved: int = 0,
) -> FormattedAnswer:
    """
    Format an agent answer into Slack Block Kit blocks.

    Args:
        answer_text: The synthesized answer (may contain Slack markdown)
        sources: List of cited sources with scores
        latency_seconds: How long the query took
        model: Which LLM was used
        chunks_retrieved: How many chunks were retrieved from the knowledge base
    """
    blocks: list[dict] = []

    # Header
    blocks.append({
        "type": "header",
        "text": {"type": "plain_text", "text": "OnCall Knowledge Agent", "emoji": True}
    })

    # Answer body
    blocks.append({
        "type": "section",
        "text": {"type": "mrkdwn", "text": answer_text}
    })

    # Divider before sources
    if sources:
        blocks.append({"type": "divider"})

        # Sources section
        source_lines = ["*Sources:*"]
        for src in sources:
            score_pct = f"{src.score:.0%}"
            emoji = _doc_type_emoji(src.doc_type)
            source_lines.append(
                f"  [{src.index}] {emoji} {src.title} · _{src.doc_type}_ · {src.service} · relevance: {score_pct}"
            )

        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": "\n".join(source_lines)}
        })

    # Footer with performance stats
    blocks.append({
        "type": "context",
        "elements": [
            {
                "type": "mrkdwn",
                "text": f":stopwatch: {latency_seconds:.1f}s · {model} · {chunks_retrieved} chunks retrieved"
            }
        ]
    })

    return FormattedAnswer(
        plain_text=answer_text,
        blocks=blocks,
    )


def format_thinking_message() -> list[dict]:
    """The 'thinking' placeholder shown while the agent processes the query."""
    return [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": ":mag: *Searching knowledge base...* This may take a few seconds."
            }
        }
    ]


def format_error_message(error: str) -> list[dict]:
    """Error message when something goes wrong."""
    return [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f":warning: *Something went wrong:*\n{error}\n\nPlease try again or contact the platform team."
            }
        }
    ]


def _doc_type_emoji(doc_type: str) -> str:
    """Map document types to emoji for visual scanning."""
    return {
        "postmortem": ":memo:",
        "runbook": ":book:",
        "slack_thread": ":speech_balloon:",
        "wiki": ":page_facing_up:",
    }.get(doc_type, ":page_facing_up:")
