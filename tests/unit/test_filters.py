"""
Unit tests for Pinecone metadata filter builders.

These are pure functions with no external dependencies — fast to test.
"""

from src.retrieval.filters import build_pinecone_filter


class TestBuildPineconeFilter:
    def test_no_filters_returns_none(self) -> None:
        assert build_pinecone_filter() is None

    def test_doc_type_only(self) -> None:
        result = build_pinecone_filter(doc_type="postmortem")
        assert result == {"doc_type": {"$eq": "postmortem"}}

    def test_service_only(self) -> None:
        result = build_pinecone_filter(service="payments")
        assert result == {"service": {"$eq": "payments"}}

    def test_both_filters_combined_with_and(self) -> None:
        result = build_pinecone_filter(doc_type="runbook", service="auth")
        assert result == {
            "$and": [
                {"doc_type": {"$eq": "runbook"}},
                {"service": {"$eq": "auth"}},
            ]
        }

    def test_none_values_ignored(self) -> None:
        """Explicitly passing None should behave like not passing the arg."""
        assert build_pinecone_filter(doc_type=None, service=None) is None

    def test_empty_string_ignored(self) -> None:
        """Empty strings are falsy in Python, so they're treated like None."""
        result = build_pinecone_filter(doc_type="")
        assert result is None
