"""
Parsers extract clean text and structured metadata from raw documents.

We support two formats:
1. Markdown with YAML frontmatter (postmortems, runbooks)
   ---
   title: Payments Outage
   service: payments
   severity: P1
   date: 2024-01-15
   ---
   ## Summary
   The payments service went down...

2. Slack channel export JSON (from Slack's "Export" feature)
   [{"user": "U123", "text": "seeing 503s on payments", "ts": "1705344000"}, ...]

Each parser returns a ParsedDocument with:
- title, doc_type, service, metadata (structured)
- content (clean text for chunking)
"""

from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path

import frontmatter

from src.db.models import DocType


@dataclass
class ParsedDocument:
    """Output of any parser — normalized structure for the chunking stage."""
    title: str
    doc_type: DocType
    content: str  # clean text, ready for chunking
    source_url: str | None = None
    metadata: dict = field(default_factory=dict)


def parse_markdown(file_path: Path) -> ParsedDocument:
    """
    Parse a markdown file with optional YAML frontmatter.

    The `python-frontmatter` library splits the file into:
    - post.metadata → dict of YAML frontmatter fields
    - post.content → the markdown body

    We detect doc_type from frontmatter's `type` field, defaulting to WIKI.
    """
    post = frontmatter.load(str(file_path))

    # Extract metadata from frontmatter
    meta = dict(post.metadata)
    title = meta.pop("title", file_path.stem.replace("-", " ").title())
    doc_type_str = meta.pop("type", "wiki").lower()
    try:
        doc_type = DocType(doc_type_str)
    except ValueError:
        doc_type = DocType.WIKI

    return ParsedDocument(
        title=title,
        doc_type=doc_type,
        content=post.content,
        source_url=meta.pop("url", None),
        metadata=meta,
    )


def parse_slack_export(file_path: Path) -> ParsedDocument:
    """
    Parse a Slack channel export JSON file.

    Slack exports are arrays of message objects. We concatenate them
    into a readable thread format:
        [2024-01-15 10:00] U123: seeing 503s on payments
        [2024-01-15 10:05] U456: checking the pods now

    This gives the embedding model temporal context about the conversation.
    """
    with open(file_path) as f:
        messages = json.load(f)

    lines = []
    for msg in messages:
        if msg.get("subtype") in ("channel_join", "channel_leave"):
            continue  # skip noise
        ts = datetime.fromtimestamp(float(msg["ts"]))
        user = msg.get("user", "unknown")
        text = msg.get("text", "")
        lines.append(f"[{ts:%Y-%m-%d %H:%M}] {user}: {text}")

    # Derive title from filename: "inc-payments-2024-01-15.json" → "inc payments 2024 01 15"
    title = file_path.stem.replace("-", " ").title()

    return ParsedDocument(
        title=title,
        doc_type=DocType.SLACK_THREAD,
        content="\n".join(lines),
        metadata={"channel": file_path.stem, "message_count": len(messages)},
    )


def parse_file(file_path: Path) -> ParsedDocument:
    """Route to the correct parser based on file extension."""
    if file_path.suffix == ".json":
        return parse_slack_export(file_path)
    elif file_path.suffix in (".md", ".markdown"):
        return parse_markdown(file_path)
    else:
        raise ValueError(f"Unsupported file type: {file_path.suffix}")
