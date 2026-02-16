"""
Embedding service — converts text chunks into 1536-dimensional vectors.

HOW EMBEDDINGS WORK (portfolio talking point):
Embeddings map text to a point in high-dimensional space where semantically
similar texts are close together. "database connection pool exhaustion" and
"DB pool ran out of connections" will have vectors pointing in nearly the
same direction, even though they share few words.

We use OpenAI's text-embedding-3-small:
- 1536 dimensions
- Best price/performance for English technical text
- Same tokenizer as GPT-4o (cl100k_base)

BATCHING:
OpenAI's embedding API accepts up to 2048 texts per call. We batch in
groups of 100 to balance throughput with memory usage.
"""

from openai import AsyncOpenAI

from src.config import settings

_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

BATCH_SIZE = 100


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Embed a list of texts into vectors using OpenAI's API.

    Args:
        texts: List of text strings to embed

    Returns:
        List of embedding vectors (each is a list of 1536 floats)
        Order matches the input texts list.
    """
    all_embeddings: list[list[float]] = []

    # Process in batches to avoid API limits and memory issues
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i : i + BATCH_SIZE]

        response = await _client.embeddings.create(
            model=settings.OPENAI_EMBEDDING_MODEL,
            input=batch,
        )

        # Response data is ordered by index, but we sort to be safe
        batch_embeddings = [item.embedding for item in sorted(response.data, key=lambda x: x.index)]
        all_embeddings.extend(batch_embeddings)

    return all_embeddings


async def embed_query(text: str) -> list[float]:
    """
    Embed a single query string. Convenience wrapper for retrieval.

    We keep this separate from embed_texts because query embedding
    might use different parameters in the future (e.g., query prefix
    for asymmetric embedding models).
    """
    response = await _client.embeddings.create(
        model=settings.OPENAI_EMBEDDING_MODEL,
        input=text,
    )
    return response.data[0].embedding
