"""
Unit tests for Slack Block Kit formatters.

These verify the structure of Block Kit JSON is valid and contains
the expected content. No Slack API calls needed.
"""

from src.slack.formatters import (
    SourceCitation,
    format_answer,
    format_error_message,
    format_thinking_message,
)


class TestFormatAnswer:
    def test_basic_answer_has_required_blocks(self) -> None:
        result = format_answer(
            answer_text="The service is down due to a DB issue.",
            sources=[],
            latency_seconds=2.5,
        )
        # Should have: header, answer section, footer (context)
        assert len(result.blocks) >= 3
        assert result.blocks[0]["type"] == "header"
        assert result.plain_text == "The service is down due to a DB issue."

    def test_sources_included_when_provided(self) -> None:
        sources = [
            SourceCitation(index=1, title="Payments Outage", doc_type="postmortem", score=0.92, service="payments"),
            SourceCitation(index=2, title="Payments Runbook", doc_type="runbook", score=0.87, service="payments"),
        ]
        result = format_answer(
            answer_text="Check the connection pool.",
            sources=sources,
            latency_seconds=3.1,
            chunks_retrieved=5,
        )
        # Should include divider + sources section
        block_types = [b["type"] for b in result.blocks]
        assert "divider" in block_types

        # Find the sources block and check content
        sources_block = [b for b in result.blocks if b["type"] == "section" and "Sources" in b["text"]["text"]]
        assert len(sources_block) == 1
        assert "Payments Outage" in sources_block[0]["text"]["text"]
        assert "Payments Runbook" in sources_block[0]["text"]["text"]

    def test_footer_shows_stats(self) -> None:
        result = format_answer(
            answer_text="Answer here.",
            sources=[],
            latency_seconds=4.2,
            model="gpt-4o",
            chunks_retrieved=8,
        )
        context_block = result.blocks[-1]
        assert context_block["type"] == "context"
        text = context_block["elements"][0]["text"]
        assert "4.2s" in text
        assert "gpt-4o" in text
        assert "8 chunks" in text


class TestFormatThinkingMessage:
    def test_returns_valid_blocks(self) -> None:
        blocks = format_thinking_message()
        assert len(blocks) == 1
        assert blocks[0]["type"] == "section"
        assert "Searching" in blocks[0]["text"]["text"]


class TestFormatErrorMessage:
    def test_includes_error_text(self) -> None:
        blocks = format_error_message("Connection refused")
        assert len(blocks) == 1
        assert "Connection refused" in blocks[0]["text"]["text"]
        assert "warning" in blocks[0]["text"]["text"]
