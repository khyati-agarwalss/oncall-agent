"""
Text chunking for the RAG pipeline.

WHY CHUNKING MATTERS (portfolio talking point):
- LLMs have context windows, but stuffing 10,000 tokens of context degrades quality
- Retrieval works best when each chunk is a coherent "unit of information"
- 400 tokens ≈ a solid paragraph — enough to contain a root cause or a runbook step
- 50-token overlap ensures we don't lose information at chunk boundaries

STRATEGY: Recursive character splitting
1. Try to split on double newlines (paragraph boundaries)
2. If a paragraph is still too long, split on single newlines
3. If still too long, split on sentences (". ")
4. Last resort: split on spaces (word boundaries)

This preserves the most meaningful boundaries first.

CONTEXT HEADERS:
Each chunk is prefixed with "[Postmortem: Payments Outage | Service: payments]"
This gives the embedding model extra signal about what the chunk is about,
dramatically improving retrieval quality. This is a subtle but impactful detail
that separates good RAG from bad RAG.
"""

from dataclasses import dataclass

import tiktoken

# Use the same tokenizer as GPT-4o / text-embedding-3-small
_ENCODER = tiktoken.get_encoding("cl100k_base")

# Splitting hierarchy: try the first separator, fall back to the next
_SEPARATORS = ["\n\n", "\n", ". ", " "]


@dataclass
class TextChunk:
    """A chunk of text ready for embedding."""
    content: str  # includes the context header
    token_count: int
    chunk_index: int


def count_tokens(text: str) -> int:
    """Count tokens using the same tokenizer as our embedding model."""
    return len(_ENCODER.encode(text))


def _build_context_header(title: str, doc_type: str, metadata: dict) -> str:
    """
    Build a prefix like: [Postmortem: Payments Outage | Service: payments]

    This is prepended to every chunk before embedding. It helps the embedding
    model understand what this chunk is about even in isolation.
    """
    parts = [f"{doc_type.title()}: {title}"]
    if service := metadata.get("service"):
        parts.append(f"Service: {service}")
    return f"[{' | '.join(parts)}] "


def _split_text(text: str, separator: str) -> list[str]:
    """Split text by separator, keeping non-empty parts."""
    return [part.strip() for part in text.split(separator) if part.strip()]


def chunk_text(
    text: str,
    title: str = "",
    doc_type: str = "wiki",
    metadata: dict | None = None,
    max_tokens: int = 400,
    overlap_tokens: int = 50,
) -> list[TextChunk]:
    """
    Split text into chunks of ~max_tokens with overlap.

    Args:
        text: The full document text to chunk
        title: Document title (for context header)
        doc_type: Document type (for context header)
        metadata: Document metadata (for context header, e.g. service name)
        max_tokens: Target chunk size in tokens
        overlap_tokens: Number of overlapping tokens between chunks

    Returns:
        List of TextChunk objects ready for embedding
    """
    if metadata is None:
        metadata = {}

    header = _build_context_header(title, doc_type, metadata)
    header_tokens = count_tokens(header)
    effective_max = max_tokens - header_tokens  # reserve space for header

    # Step 1: Split into initial segments using the finest separator that works
    segments = _recursive_split(text, effective_max)

    # Step 2: Merge small segments and create overlapping chunks
    chunks: list[TextChunk] = []
    current_text = ""
    current_tokens = 0

    for segment in segments:
        seg_tokens = count_tokens(segment)

        # If adding this segment would exceed the limit, finalize current chunk
        if current_tokens + seg_tokens > effective_max and current_text:
            chunk_content = header + current_text.strip()
            chunks.append(TextChunk(
                content=chunk_content,
                token_count=count_tokens(chunk_content),
                chunk_index=len(chunks),
            ))

            # Overlap: keep the last ~overlap_tokens worth of text
            overlap_text = _get_overlap(current_text, overlap_tokens)
            current_text = overlap_text + " " + segment
            current_tokens = count_tokens(current_text)
        else:
            current_text += (" " if current_text else "") + segment
            current_tokens = count_tokens(current_text)

    # Don't forget the last chunk
    if current_text.strip():
        chunk_content = header + current_text.strip()
        chunks.append(TextChunk(
            content=chunk_content,
            token_count=count_tokens(chunk_content),
            chunk_index=len(chunks),
        ))

    return chunks


def _recursive_split(text: str, max_tokens: int) -> list[str]:
    """
    Recursively split text using progressively finer separators.
    Tries to keep text at natural boundaries (paragraphs > lines > sentences > words).
    """
    if count_tokens(text) <= max_tokens:
        return [text]

    for separator in _SEPARATORS:
        parts = _split_text(text, separator)
        if len(parts) > 1:
            result = []
            for part in parts:
                result.extend(_recursive_split(part, max_tokens))
            return result

    # Absolute fallback: hard split by tokens (should rarely happen)
    tokens = _ENCODER.encode(text)
    result = []
    for i in range(0, len(tokens), max_tokens):
        result.append(_ENCODER.decode(tokens[i:i + max_tokens]))
    return result


def _get_overlap(text: str, overlap_tokens: int) -> str:
    """Get the last `overlap_tokens` tokens of text as a string."""
    tokens = _ENCODER.encode(text)
    if len(tokens) <= overlap_tokens:
        return text
    return _ENCODER.decode(tokens[-overlap_tokens:])
