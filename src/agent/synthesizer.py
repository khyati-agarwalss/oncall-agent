"""
Synthesizer — generates the final answer with citations.

This is the last step in the agentic loop. It takes:
- The original question
- Retrieved context chunks (with scores and source info)
- The reasoning trace from intermediate steps

And produces a coherent, cited answer formatted for Slack.

TOKEN BUDGETING (portfolio talking point):
We can't just dump all retrieved chunks into the prompt — that could
exceed the context window or waste money on low-relevance content.
Instead, we:
1. Sort chunks by relevance score (highest first)
2. Add chunks until we hit a token budget (6000 tokens)
3. Skip duplicate/near-duplicate chunks
This keeps costs predictable and answer quality high.
"""

import logging
from dataclasses import dataclass

from openai import AsyncOpenAI

from src.agent.prompts import SYNTHESIZER_SYSTEM, SYNTHESIZER_USER
from src.config import settings
from src.ingestion.chunker import count_tokens
from src.retrieval.service import RetrievalResult

logger = logging.getLogger(__name__)

_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

# Maximum tokens of context to send to the synthesizer.
# GPT-4o has a 128K window, but more context ≠ better answers.
# 6000 tokens ≈ 15 chunks ≈ plenty for most questions.
MAX_CONTEXT_TOKENS = 6000


@dataclass
class SynthesisResult:
    """The synthesizer's output."""
    answer: str
    model_used: str
    total_tokens: int
    context_tokens: int  # how many tokens of context were actually used


async def synthesize(
    question: str,
    chunks: list[RetrievalResult],
    reasoning_trace: list[str],
) -> SynthesisResult:
    """
    Generate a final answer from retrieved chunks and reasoning.

    Args:
        question: The original user question
        chunks: Retrieved chunks, sorted by relevance
        reasoning_trace: Summaries from the reasoning steps

    Returns:
        SynthesisResult with the answer text and usage stats
    """
    # Step 1: Budget context tokens — take highest-scored chunks first
    budgeted_chunks = _budget_context(chunks)

    # Step 2: Format context as numbered sources for the prompt
    context_text = _format_context(budgeted_chunks)
    context_tokens = count_tokens(context_text)

    # Step 3: Format reasoning trace
    reasoning_text = "\n".join(reasoning_trace) if reasoning_trace else "No intermediate reasoning."

    # Step 4: Call GPT-4o for final synthesis
    response = await _client.chat.completions.create(
        model=settings.OPENAI_CHAT_MODEL,
        messages=[
            {"role": "system", "content": SYNTHESIZER_SYSTEM},
            {
                "role": "user",
                "content": SYNTHESIZER_USER.format(
                    question=question,
                    context=context_text,
                    reasoning_trace=reasoning_text,
                ),
            },
        ],
        temperature=0.2,  # slightly creative for natural language, but mostly factual
        max_tokens=1500,
    )

    answer = response.choices[0].message.content or "I couldn't generate an answer."
    total_tokens = response.usage.total_tokens if response.usage else 0

    return SynthesisResult(
        answer=answer,
        model_used=settings.OPENAI_CHAT_MODEL,
        total_tokens=total_tokens,
        context_tokens=context_tokens,
    )


def _budget_context(chunks: list[RetrievalResult]) -> list[RetrievalResult]:
    """
    Select chunks that fit within the token budget.

    Takes chunks in relevance order (highest score first) and adds them
    until the budget is exhausted. This ensures the most relevant
    information always makes it into the prompt.
    """
    budgeted: list[RetrievalResult] = []
    total_tokens = 0
    seen_content: set[str] = set()  # deduplicate near-identical chunks

    for chunk in chunks:
        # Skip duplicates (can happen when overlapping chunks match)
        content_key = chunk.content[:200]
        if content_key in seen_content:
            continue
        seen_content.add(content_key)

        chunk_tokens = count_tokens(chunk.content)
        if total_tokens + chunk_tokens > MAX_CONTEXT_TOKENS:
            break

        budgeted.append(chunk)
        total_tokens += chunk_tokens

    return budgeted


def _format_context(chunks: list[RetrievalResult]) -> str:
    """
    Format chunks as numbered sources for the synthesizer prompt.

    Output looks like:
        [1] (postmortem, payments, score: 0.92) "Payments Outage Postmortem"
        The payments service experienced a complete outage lasting 47 minutes...

        [2] (runbook, payments, score: 0.87) "Payments Service Runbook"
        Check pod status: kubectl get pods -n production -l app=payments-api...
    """
    if not chunks:
        return "No relevant context found in the knowledge base."

    sections: list[str] = []
    for i, chunk in enumerate(chunks, 1):
        header = f"[{i}] ({chunk.doc_type}, {chunk.service}, score: {chunk.score:.2f}) \"{chunk.document_title}\""
        sections.append(f"{header}\n{chunk.content}")

    return "\n\n".join(sections)
