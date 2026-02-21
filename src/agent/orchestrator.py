"""
Agent Orchestrator — the brain of the On-Call Knowledge Agent.

THIS IS THE MOST IMPORTANT FILE IN THE PROJECT.

It implements the Plan → Retrieve → Reason → Synthesize loop:

    ┌─────────────────────────────────────────────────────────┐
    │                    User Question                         │
    └───────────────────────┬─────────────────────────────────┘
                            │
                            ▼
    ┌─────────────────────────────────────────────────────────┐
    │  PLAN: Decompose question into 1-3 sub-queries           │
    │  (planner.py → GPT-4o → JSON with search params)         │
    └───────────────────────┬─────────────────────────────────┘
                            │
                  ┌─────────┴─────────┐
                  │  For each sub-query │
                  └─────────┬─────────┘
                            │
                            ▼
    ┌─────────────────────────────────────────────────────────┐
    │  RETRIEVE: Embed query → Pinecone search → hydrate text  │
    │  (retrieval/service.py)                                  │
    └───────────────────────┬─────────────────────────────────┘
                            │
                            ▼
    ┌─────────────────────────────────────────────────────────┐
    │  REASON: Evaluate results — are they relevant?           │
    │  Should we refine and search again?                      │
    │  (GPT-4o → JSON with findings + optional follow-up)      │
    └───────────────────────┬─────────────────────────────────┘
                            │
              ┌─────────────┴─────────────┐
              │ If follow_up_query exists  │──── RETRIEVE again (max 3 total)
              │ and iterations < MAX       │
              └─────────────┬─────────────┘
                            │
                            ▼
    ┌─────────────────────────────────────────────────────────┐
    │  SYNTHESIZE: Generate final answer with citations         │
    │  (synthesizer.py → GPT-4o → Slack-formatted answer)      │
    └─────────────────────────────────────────────────────────┘

WHY THIS IS "AGENTIC" (not just RAG):
- Simple RAG: embed question → search → LLM answer. One shot.
- This agent: PLANS its search strategy, EVALUATES intermediate results,
  ADAPTS by doing follow-up searches, then SYNTHESIZES with full context.
  It makes decisions about its own retrieval process.
"""

import json
import logging
import time
from dataclasses import dataclass

from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncSession

from src.agent.planner import QueryPlan, SubQuery, decompose
from src.agent.prompts import REASONER_SYSTEM, REASONER_USER
from src.agent.synthesizer import SynthesisResult, synthesize
from src.config import settings
from src.db.models import QueryLog
from src.retrieval import service as retrieval_service
from src.retrieval.service import RetrievalResult

logger = logging.getLogger(__name__)

_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

# Safety bound: maximum total retrieval iterations across all sub-queries.
# Prevents runaway API calls if the reasoner keeps suggesting follow-ups.
MAX_RETRIEVAL_ITERATIONS = 5


@dataclass
class AgentResult:
    """The final output of the orchestrator."""
    answer: str
    sources: list[RetrievalResult]
    plan: QueryPlan
    reasoning_trace: list[str]
    model_used: str
    total_tokens: int
    latency_ms: int


class AgentOrchestrator:
    """
    Orchestrates the full agentic RAG loop.

    Usage:
        orchestrator = AgentOrchestrator(session=db_session)
        result = await orchestrator.run(
            question="Why is payments returning 503s?",
            user_id="U123",
            channel_id="C456",
        )
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def run(
        self,
        question: str,
        user_id: str,
        channel_id: str,
        thread_ts: str | None = None,
    ) -> AgentResult:
        """
        Run the full Plan → Retrieve → Reason → Synthesize loop.

        This is the main entry point called by the Slack handler.
        """
        start_time = time.monotonic()
        total_iterations = 0

        # ── STEP 1: PLAN ──────────────────────────────────────
        plan = await decompose(question)
        logger.info(
            f"Planner decomposed into {len(plan.sub_queries)} sub-queries: "
            f"{[sq.text for sq in plan.sub_queries]}"
        )

        # ── STEP 2: ITERATIVE RETRIEVE + REASON ──────────────
        all_chunks: list[RetrievalResult] = []
        reasoning_trace: list[str] = []

        for sub_query in plan.sub_queries:
            if total_iterations >= MAX_RETRIEVAL_ITERATIONS:
                logger.info("Hit max retrieval iterations, stopping.")
                break

            # Retrieve
            chunks = await self._retrieve(sub_query)
            all_chunks.extend(chunks)
            total_iterations += 1

            # Reason about results
            reasoning = await self._reason(
                question=question,
                sub_query=sub_query,
                chunks=chunks,
                prior_reasoning=reasoning_trace,
            )
            reasoning_trace.append(reasoning.key_findings)

            # Adaptive follow-up: if the reasoner suggests a refined search, do it
            if reasoning.follow_up_query and total_iterations < MAX_RETRIEVAL_ITERATIONS:
                logger.info(f"Reasoner suggested follow-up: {reasoning.follow_up_query}")
                follow_up = SubQuery(
                    text=reasoning.follow_up_query,
                    doc_type_filter=reasoning.follow_up_doc_type,
                    service_filter=reasoning.follow_up_service,
                )
                follow_up_chunks = await self._retrieve(follow_up)
                all_chunks.extend(follow_up_chunks)
                total_iterations += 1

                # Brief reasoning on follow-up results
                follow_up_reasoning = await self._reason(
                    question=question,
                    sub_query=follow_up,
                    chunks=follow_up_chunks,
                    prior_reasoning=reasoning_trace,
                )
                reasoning_trace.append(follow_up_reasoning.key_findings)

        # Deduplicate chunks (same chunk may be retrieved by multiple sub-queries)
        all_chunks = self._deduplicate_chunks(all_chunks)

        # Sort by score descending
        all_chunks.sort(key=lambda c: c.score, reverse=True)

        # ── STEP 3: SYNTHESIZE ────────────────────────────────
        synthesis = await synthesize(
            question=question,
            chunks=all_chunks,
            reasoning_trace=reasoning_trace,
        )

        elapsed_ms = int((time.monotonic() - start_time) * 1000)

        # ── STEP 4: LOG ──────────────────────────────────────
        await self._log_query(
            question=question,
            user_id=user_id,
            channel_id=channel_id,
            thread_ts=thread_ts,
            plan=plan,
            chunks=all_chunks,
            synthesis=synthesis,
            reasoning_trace=reasoning_trace,
            latency_ms=elapsed_ms,
        )

        return AgentResult(
            answer=synthesis.answer,
            sources=all_chunks,
            plan=plan,
            reasoning_trace=reasoning_trace,
            model_used=synthesis.model_used,
            total_tokens=synthesis.total_tokens,
            latency_ms=elapsed_ms,
        )

    async def _retrieve(self, sub_query: SubQuery) -> list[RetrievalResult]:
        """Execute a single retrieval sub-query."""
        return await retrieval_service.search(
            query=sub_query.text,
            session=self.session,
            top_k=5,
            doc_type=sub_query.doc_type_filter,
            service=sub_query.service_filter,
        )

    async def _reason(
        self,
        question: str,
        sub_query: SubQuery,
        chunks: list[RetrievalResult],
        prior_reasoning: list[str],
    ) -> "ReasoningResult":
        """
        Evaluate retrieval results and decide if follow-up is needed.

        This is the "agentic" part — the bot reasons about what it found
        and can decide to search again with a different query.
        """
        # Format results for the prompt
        results_text = "\n\n".join(
            f"[Score: {c.score:.2f}] ({c.doc_type}, {c.service}) {c.document_title}\n{c.content[:500]}"
            for c in chunks
        ) if chunks else "No results found."

        prior_text = "\n".join(prior_reasoning) if prior_reasoning else "None yet."

        response = await _client.chat.completions.create(
            model=settings.OPENAI_CHAT_MODEL,
            messages=[
                {"role": "system", "content": REASONER_SYSTEM},
                {
                    "role": "user",
                    "content": REASONER_USER.format(
                        question=question,
                        sub_query=sub_query.text,
                        results=results_text,
                        prior_reasoning=prior_text,
                    ),
                },
            ],
            temperature=0.0,
            max_tokens=300,
        )

        raw = response.choices[0].message.content or ""

        try:
            parsed = json.loads(raw)
            return ReasoningResult(
                relevant=parsed.get("relevant", True),
                key_findings=parsed.get("key_findings", "No findings."),
                follow_up_query=parsed.get("follow_up_query"),
                follow_up_doc_type=parsed.get("follow_up_doc_type"),
                follow_up_service=parsed.get("follow_up_service"),
            )
        except (json.JSONDecodeError, KeyError):
            logger.warning(f"Reasoner failed to parse: {raw}")
            return ReasoningResult(
                relevant=True,
                key_findings="Results retrieved (reasoning unavailable).",
                follow_up_query=None,
            )

    def _deduplicate_chunks(self, chunks: list[RetrievalResult]) -> list[RetrievalResult]:
        """Remove duplicate chunks (same chunk_id retrieved by different sub-queries)."""
        seen: set[str] = set()
        unique: list[RetrievalResult] = []
        for chunk in chunks:
            if chunk.chunk_id not in seen:
                seen.add(chunk.chunk_id)
                unique.append(chunk)
        return unique

    async def _log_query(
        self,
        question: str,
        user_id: str,
        channel_id: str,
        thread_ts: str | None,
        plan: QueryPlan,
        chunks: list[RetrievalResult],
        synthesis: SynthesisResult,
        reasoning_trace: list[str],
        latency_ms: int,
    ) -> None:
        """
        Persist the Q&A interaction to the query_logs table.

        This is your evaluation dataset. Later you can:
        - Analyze which questions the bot struggles with
        - Measure latency trends
        - Track token costs
        - Add user feedback (thumbs up/down)
        """
        log = QueryLog(
            slack_user_id=user_id,
            slack_channel_id=channel_id,
            slack_thread_ts=thread_ts,
            question=question,
            decomposed_queries=[sq.text for sq in plan.sub_queries],
            retrieved_chunk_ids=[c.chunk_id for c in chunks],
            answer=synthesis.answer,
            model_used=synthesis.model_used,
            total_tokens=synthesis.total_tokens,
            latency_ms=latency_ms,
        )
        self.session.add(log)
        await self.session.flush()


@dataclass
class ReasoningResult:
    """Output of the reasoning step."""
    relevant: bool
    key_findings: str
    follow_up_query: str | None = None
    follow_up_doc_type: str | None = None
    follow_up_service: str | None = None
