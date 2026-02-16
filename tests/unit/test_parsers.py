"""
Unit tests for document parsers.

Tests markdown (with frontmatter) and Slack export JSON parsing.
Uses the fixture files in tests/fixtures/.
"""

from pathlib import Path

from src.db.models import DocType
from src.ingestion.parsers import parse_file, parse_markdown, parse_slack_export

FIXTURES = Path(__file__).parent.parent / "fixtures"


class TestParseMarkdown:
    def test_extracts_frontmatter(self) -> None:
        result = parse_markdown(FIXTURES / "sample_postmortem.md")
        assert result.title == "Test Postmortem"
        assert result.doc_type == DocType.POSTMORTEM
        assert result.metadata.get("service") == "test-service"
        assert result.metadata.get("severity") == "P2"

    def test_extracts_body_content(self) -> None:
        result = parse_markdown(FIXTURES / "sample_postmortem.md")
        assert "misconfigured timeout" in result.content
        assert "circuit breakers" in result.content

    def test_runbook_type(self) -> None:
        result = parse_markdown(FIXTURES / "sample_runbook.md")
        assert result.doc_type == DocType.RUNBOOK
        assert "kubectl" in result.content


class TestParseSlackExport:
    def test_extracts_messages(self) -> None:
        result = parse_slack_export(FIXTURES / "slack_channel_export.json")
        assert result.doc_type == DocType.SLACK_THREAD
        assert "seeing errors" in result.content
        assert "U_TEST1" in result.content

    def test_message_count_in_metadata(self) -> None:
        result = parse_slack_export(FIXTURES / "slack_channel_export.json")
        assert result.metadata["message_count"] == 3


class TestParseFile:
    def test_routes_markdown(self) -> None:
        result = parse_file(FIXTURES / "sample_postmortem.md")
        assert result.doc_type == DocType.POSTMORTEM

    def test_routes_json(self) -> None:
        result = parse_file(FIXTURES / "slack_channel_export.json")
        assert result.doc_type == DocType.SLACK_THREAD

    def test_unsupported_extension_raises(self) -> None:
        import pytest
        with pytest.raises(ValueError, match="Unsupported"):
            parse_file(Path("test.xyz"))
