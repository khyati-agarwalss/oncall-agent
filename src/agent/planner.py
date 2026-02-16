"""
Query Planner — decomposes user questions into retrieval sub-queries.

WHY DECOMPOSITION MATTERS (portfolio talking point):
A question like "Why is payments returning 503s and how do I fix it?"
needs two types of information:
  1. Past incidents with similar symptoms (postmortems)
  2. Step-by-step remediation procedures (runbooks)

A single vector search might retrieve one or the other, but not both.
By decomposing into sub-queries with doc_type filters, we ensure the
retrieval stage covers all relevant knowledge.

This is what makes the bot "agentic" — it plans its own retrieval
strategy rather than doing one naive search.
"""

import json
import logging
from dataclasses import dataclass

from openai import AsyncOpenAI

from src.agent.prompts import PLANNER_SYSTEM, PLANNER_USER
from src.config import settings

logger = logging.getLogger(__name__)

_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)


@dataclass
class SubQuery:
    """A single focused sub-query for the retrieval stage."""
    text: str
    doc_type_filter: str | None = None
    service_filter: str | None = None


@dataclass
class QueryPlan:
    """The planner's output: a list of sub-queries to execute."""
    sub_queries: list[SubQuery]
    raw_response: str  # the raw LLM output (for debugging/logging)


async def decompose(question: str) -> QueryPlan:
    """
    Decompose a user question into 1-3 focused sub-queries.

    Uses GPT-4o to analyze the question and determine what types of
    documents would be most helpful, then creates targeted sub-queries
    with appropriate metadata filters.

    Falls back to a single unfiltered search if LLM output is unparseable.
    """
    response = await _client.chat.completions.create(
        model=settings.OPENAI_CHAT_MODEL,
        messages=[
            {"role": "system", "content": PLANNER_SYSTEM},
            {"role": "user", "content": PLANNER_USER.format(question=question)},
        ],
        temperature=0.0,  # deterministic output for consistent planning
        max_tokens=500,
    )

    raw = response.choices[0].message.content or ""

    try:
        parsed = json.loads(raw)
        sub_queries = [
            SubQuery(
                text=sq["text"],
                doc_type_filter=sq.get("doc_type_filter"),
                service_filter=sq.get("service_filter"),
            )
            for sq in parsed["sub_queries"]
        ]

        # Safety bound: never more than 3 sub-queries
        sub_queries = sub_queries[:3]

        if not sub_queries:
            raise ValueError("Empty sub_queries list")

        return QueryPlan(sub_queries=sub_queries, raw_response=raw)

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        # Graceful fallback: if LLM returns garbage, do a single direct search.
        # This ensures the bot always produces SOME answer rather than crashing.
        logger.warning(f"Planner failed to parse LLM output: {e}. Raw: {raw}")
        return QueryPlan(
            sub_queries=[SubQuery(text=question)],
            raw_response=raw,
        )
