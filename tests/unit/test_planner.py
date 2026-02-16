"""
Unit tests for the query planner.

We mock the OpenAI API to test:
1. Correct parsing of well-formed LLM output
2. Graceful fallback when LLM returns garbage
3. Safety bound (max 3 sub-queries)

These tests run without any API keys or network calls.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agent.planner import decompose


def _mock_openai_response(content: str) -> MagicMock:
    """Create a mock OpenAI chat completion response."""
    choice = MagicMock()
    choice.message.content = content
    response = MagicMock()
    response.choices = [choice]
    return response


@pytest.fixture
def mock_openai():
    """Patch the OpenAI client used by the planner."""
    with patch("src.agent.planner._client") as mock:
        mock.chat.completions.create = AsyncMock()
        yield mock


class TestDecompose:
    async def test_simple_question_single_subquery(self, mock_openai) -> None:
        """Simple question should produce 1 sub-query."""
        mock_openai.chat.completions.create.return_value = _mock_openai_response(
            '{"sub_queries": [{"text": "payments 503 errors", "doc_type_filter": "runbook", "service_filter": "payments"}]}'
        )

        plan = await decompose("Why is payments returning 503?")

        assert len(plan.sub_queries) == 1
        assert plan.sub_queries[0].text == "payments 503 errors"
        assert plan.sub_queries[0].doc_type_filter == "runbook"
        assert plan.sub_queries[0].service_filter == "payments"

    async def test_complex_question_multiple_subqueries(self, mock_openai) -> None:
        """Complex question should produce multiple sub-queries."""
        mock_openai.chat.completions.create.return_value = _mock_openai_response(
            '{"sub_queries": ['
            '{"text": "payments 503 errors troubleshooting", "doc_type_filter": "runbook", "service_filter": "payments"},'
            '{"text": "past incidents payments 503", "doc_type_filter": "postmortem", "service_filter": "payments"}'
            ']}'
        )

        plan = await decompose("Payments is 503ing, same thing happened last month")

        assert len(plan.sub_queries) == 2
        assert plan.sub_queries[0].doc_type_filter == "runbook"
        assert plan.sub_queries[1].doc_type_filter == "postmortem"

    async def test_max_three_subqueries_enforced(self, mock_openai) -> None:
        """Even if LLM returns 5 sub-queries, we cap at 3."""
        mock_openai.chat.completions.create.return_value = _mock_openai_response(
            '{"sub_queries": ['
            '{"text": "q1"}, {"text": "q2"}, {"text": "q3"}, {"text": "q4"}, {"text": "q5"}'
            ']}'
        )

        plan = await decompose("A very complex question")

        assert len(plan.sub_queries) == 3

    async def test_malformed_json_falls_back(self, mock_openai) -> None:
        """If LLM returns garbage, fall back to single direct search."""
        mock_openai.chat.completions.create.return_value = _mock_openai_response(
            "This is not JSON at all!"
        )

        plan = await decompose("What should I do?")

        assert len(plan.sub_queries) == 1
        assert plan.sub_queries[0].text == "What should I do?"
        assert plan.sub_queries[0].doc_type_filter is None

    async def test_null_filters_parsed_as_none(self, mock_openai) -> None:
        """JSON null values should become Python None."""
        mock_openai.chat.completions.create.return_value = _mock_openai_response(
            '{"sub_queries": [{"text": "general search", "doc_type_filter": null, "service_filter": null}]}'
        )

        plan = await decompose("Tell me about recent incidents")

        assert plan.sub_queries[0].doc_type_filter is None
        assert plan.sub_queries[0].service_filter is None
