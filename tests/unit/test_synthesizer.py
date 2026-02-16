"""
Unit tests for the synthesizer.

Tests the context budgeting logic (pure functions, no API calls)
and the LLM synthesis step (mocked).
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agent.synthesizer import _budget_context, _format_context, synthesize
from src.retrieval.service import RetrievalResult


def _make_chunk(
    chunk_id: str = "chunk_1",
    content: str = "Some content here.",
    score: float = 0.9,
    title: str = "Test Doc",
    doc_type: str = "postmortem",
    service: str = "payments",
) -> RetrievalResult:
    """Factory for test RetrievalResult objects."""
    return RetrievalResult(
        chunk_id=chunk_id,
        content=content,
        score=score,
        document_title=title,
        doc_type=doc_type,
        service=service,
        source_url=None,
        chunk_index=0,
    )


class TestBudgetContext:
    def test_all_chunks_fit_within_budget(self) -> None:
        """When total tokens < budget, all chunks are returned."""
        chunks = [_make_chunk(chunk_id=f"c{i}", content=f"Short text {i}.") for i in range(3)]
        result = _budget_context(chunks)
        assert len(result) == 3

    def test_exceeding_budget_truncates(self) -> None:
        """When total tokens > budget, low-ranked chunks are dropped."""
        # Create chunks with ~100 tokens each. With MAX_CONTEXT_TOKENS=6000,
        # we should be able to fit many, but let's use really big chunks.
        big_content = "word " * 2000  # ~2000 tokens
        chunks = [
            _make_chunk(chunk_id=f"c{i}", content=big_content, score=0.9 - i * 0.1)
            for i in range(5)
        ]
        result = _budget_context(chunks)
        # Should fit ~3 chunks (3 × 2000 = 6000)
        assert len(result) < 5
        assert len(result) >= 1

    def test_duplicates_removed(self) -> None:
        """Chunks with identical first 200 chars are deduplicated."""
        same_content = "Exactly the same content for dedup testing. " * 10
        chunks = [
            _make_chunk(chunk_id="c1", content=same_content, score=0.9),
            _make_chunk(chunk_id="c2", content=same_content, score=0.8),
        ]
        result = _budget_context(chunks)
        assert len(result) == 1


class TestFormatContext:
    def test_empty_chunks(self) -> None:
        result = _format_context([])
        assert "No relevant context" in result

    def test_numbered_sources(self) -> None:
        chunks = [
            _make_chunk(chunk_id="c1", title="Doc A", score=0.92),
            _make_chunk(chunk_id="c2", title="Doc B", score=0.85),
        ]
        result = _format_context(chunks)
        assert "[1]" in result
        assert "[2]" in result
        assert "Doc A" in result
        assert "Doc B" in result
        assert "0.92" in result

    def test_includes_content(self) -> None:
        chunks = [_make_chunk(content="The database connection pool was exhausted.")]
        result = _format_context(chunks)
        assert "database connection pool was exhausted" in result


class TestSynthesize:
    @pytest.fixture
    def mock_openai(self):
        with patch("src.agent.synthesizer._client") as mock:
            mock.chat.completions.create = AsyncMock()
            yield mock

    async def test_produces_answer(self, mock_openai) -> None:
        """Synthesizer should return the LLM's response."""
        usage = MagicMock()
        usage.total_tokens = 500
        choice = MagicMock()
        choice.message.content = "Check the connection pool. See [1] for details."
        response = MagicMock()
        response.choices = [choice]
        response.usage = usage
        mock_openai.chat.completions.create.return_value = response

        chunks = [_make_chunk()]
        result = await synthesize("Why is DB slow?", chunks, ["Found postmortem about DB issues."])

        assert "connection pool" in result.answer
        assert result.total_tokens == 500
        assert result.model_used == "gpt-4o"

    async def test_empty_chunks_handled(self, mock_openai) -> None:
        """Synthesizer should work even with no retrieved chunks."""
        usage = MagicMock()
        usage.total_tokens = 100
        choice = MagicMock()
        choice.message.content = "I couldn't find relevant information."
        response = MagicMock()
        response.choices = [choice]
        response.usage = usage
        mock_openai.chat.completions.create.return_value = response

        result = await synthesize("Random question", [], [])

        assert result.answer is not None
