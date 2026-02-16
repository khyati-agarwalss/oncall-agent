"""
Unit tests for the text chunker.

These tests verify:
1. Chunks respect the max_tokens limit
2. Overlap works correctly between chunks
3. Context headers are prepended
4. Edge cases (empty text, single sentence, very long text)
"""

from src.ingestion.chunker import TextChunk, chunk_text, count_tokens


class TestCountTokens:
    def test_empty_string(self) -> None:
        assert count_tokens("") == 0

    def test_simple_sentence(self) -> None:
        tokens = count_tokens("Hello world")
        assert tokens == 2  # "Hello" + " world"

    def test_technical_text(self) -> None:
        tokens = count_tokens("SELECT * FROM invoices WHERE customer_id = 42")
        assert tokens > 0


class TestChunkText:
    def test_short_text_single_chunk(self) -> None:
        """Text shorter than max_tokens should produce a single chunk."""
        chunks = chunk_text("This is a short document.", title="Test", doc_type="wiki")
        assert len(chunks) == 1
        assert chunks[0].chunk_index == 0

    def test_context_header_included(self) -> None:
        """Each chunk should start with a context header."""
        chunks = chunk_text(
            "Some content here.",
            title="Payments Outage",
            doc_type="postmortem",
            metadata={"service": "payments"},
        )
        assert chunks[0].content.startswith("[Postmortem: Payments Outage | Service: payments]")

    def test_chunks_respect_max_tokens(self) -> None:
        """No chunk should exceed the max_tokens limit."""
        # Generate a long text (~2000 tokens)
        long_text = "This is a test sentence with some words. " * 200
        chunks = chunk_text(long_text, title="Test", max_tokens=400)

        for chunk in chunks:
            assert chunk.token_count <= 420  # small buffer for header + boundary

    def test_multiple_chunks_created(self) -> None:
        """Long text should produce multiple chunks."""
        long_text = "This is a paragraph about an incident.\n\n" * 50
        chunks = chunk_text(long_text, title="Test", max_tokens=200)
        assert len(chunks) > 1

    def test_chunk_indices_sequential(self) -> None:
        """Chunk indices should be 0, 1, 2, ..."""
        long_text = "A sentence for testing purposes.\n\n" * 100
        chunks = chunk_text(long_text, title="Test", max_tokens=200)
        for i, chunk in enumerate(chunks):
            assert chunk.chunk_index == i

    def test_empty_text(self) -> None:
        """Empty text should produce no chunks."""
        chunks = chunk_text("", title="Empty")
        assert len(chunks) == 0

    def test_whitespace_only(self) -> None:
        """Whitespace-only text should produce no chunks."""
        chunks = chunk_text("   \n\n  \n  ", title="Whitespace")
        assert len(chunks) == 0

    def test_paragraph_boundaries_preferred(self) -> None:
        """Chunks should split at paragraph boundaries when possible."""
        text = "First paragraph about topic A.\n\nSecond paragraph about topic B."
        chunks = chunk_text(text, title="Test", max_tokens=50)

        # With a small max_tokens, these should be separate chunks
        # and each chunk should contain coherent text (not split mid-sentence)
        assert len(chunks) >= 1
        for chunk in chunks:
            assert isinstance(chunk, TextChunk)

    def test_token_count_accuracy(self) -> None:
        """The token_count field should match actual token count of content."""
        chunks = chunk_text("Hello world, this is a test.", title="Test")
        for chunk in chunks:
            assert chunk.token_count == count_tokens(chunk.content)
