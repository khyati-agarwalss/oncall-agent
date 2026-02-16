"""
Integration test for the full agent orchestrator loop.

This test mocks OpenAI and Pinecone to verify the full
Plan → Retrieve → Reason → Synthesize flow works end-to-end
without real API calls.

WHY THIS TEST MATTERS:
It validates that all components (planner, retrieval, reasoner,
synthesizer) are properly wired together and that the orchestrator
handles the full lifecycle including query logging.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agent.orchestrator import AgentOrchestrator
from src.retrieval.service import RetrievalResult


def _mock_chat_response(content: str, tokens: int = 100) -> MagicMock:
    """Create a mock OpenAI chat completion."""
    choice = MagicMock()
    choice.message.content = content
    usage = MagicMock()
    usage.total_tokens = tokens
    response = MagicMock()
    response.choices = [choice]
    response.usage = usage
    return response


def _mock_retrieval_results() -> list[RetrievalResult]:
    """Create mock retrieval results."""
    return [
        RetrievalResult(
            chunk_id="doc1_0",
            content="[Postmortem: Payments Outage] The root cause was DB connection pool exhaustion.",
            score=0.92,
            document_title="Payments Outage Postmortem",
            doc_type="postmortem",
            service="payments",
            source_url=None,
            chunk_index=0,
        ),
        RetrievalResult(
            chunk_id="doc2_0",
            content="[Runbook: Payments Service] Check connection pool: SELECT count(*) FROM pg_stat_activity",
            score=0.87,
            document_title="Payments Service Runbook",
            doc_type="runbook",
            service="payments",
            source_url=None,
            chunk_index=0,
        ),
    ]


@pytest.fixture
def mock_session():
    """Mock async SQLAlchemy session."""
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.execute = AsyncMock()
    return session


class TestAgentOrchestrator:
    @patch("src.agent.orchestrator._client")
    @patch("src.agent.planner._client")
    @patch("src.agent.synthesizer._client")
    @patch("src.agent.orchestrator.retrieval_service")
    async def test_full_loop(
        self,
        mock_retrieval,
        mock_synth_client,
        mock_planner_client,
        mock_orch_client,
        mock_session,
    ) -> None:
        """Full agent loop: plan → retrieve → reason → synthesize."""
        # Mock planner: returns 2 sub-queries
        mock_planner_client.chat.completions.create = AsyncMock(
            return_value=_mock_chat_response(
                '{"sub_queries": ['
                '{"text": "payments 503 troubleshooting", "doc_type_filter": "runbook", "service_filter": "payments"},'
                '{"text": "past payments 503 incidents", "doc_type_filter": "postmortem", "service_filter": "payments"}'
                "]}"
            )
        )

        # Mock retrieval: returns relevant chunks
        mock_retrieval.search = AsyncMock(return_value=_mock_retrieval_results())

        # Mock reasoner: says results are relevant, no follow-up needed
        mock_orch_client.chat.completions.create = AsyncMock(
            return_value=_mock_chat_response(
                '{"relevant": true, "key_findings": "Found DB pool exhaustion as root cause", "follow_up_query": null}'
            )
        )

        # Mock synthesizer: generates an answer
        mock_synth_client.chat.completions.create = AsyncMock(
            return_value=_mock_chat_response(
                "Based on past incidents [1], the likely cause is *DB connection pool exhaustion*. "
                "Check the pool status using the command in the runbook [2].",
                tokens=350,
            )
        )

        orchestrator = AgentOrchestrator(session=mock_session)
        result = await orchestrator.run(
            question="Why is payments returning 503 errors?",
            user_id="U_TEST",
            channel_id="C_TEST",
            thread_ts="1234567890.123456",
        )

        # Verify the result
        assert "connection pool" in result.answer.lower()
        assert result.sources  # should have retrieved chunks
        assert len(result.plan.sub_queries) == 2
        assert len(result.reasoning_trace) > 0
        assert result.latency_ms >= 0

        # Verify a QueryLog was persisted
        mock_session.add.assert_called()

    @patch("src.agent.orchestrator._client")
    @patch("src.agent.planner._client")
    @patch("src.agent.synthesizer._client")
    @patch("src.agent.orchestrator.retrieval_service")
    async def test_adaptive_followup(
        self,
        mock_retrieval,
        mock_synth_client,
        mock_planner_client,
        mock_orch_client,
        mock_session,
    ) -> None:
        """Agent should do a follow-up search when reasoner suggests one."""
        # Planner: single sub-query
        mock_planner_client.chat.completions.create = AsyncMock(
            return_value=_mock_chat_response(
                '{"sub_queries": [{"text": "auth service issues"}]}'
            )
        )

        mock_retrieval.search = AsyncMock(return_value=_mock_retrieval_results())

        # Reasoner: first call suggests a follow-up, second call says sufficient
        mock_orch_client.chat.completions.create = AsyncMock(
            side_effect=[
                _mock_chat_response(
                    '{"relevant": true, "key_findings": "Found some info", '
                    '"follow_up_query": "Redis failover auth service", '
                    '"follow_up_doc_type": "postmortem", "follow_up_service": "auth"}'
                ),
                _mock_chat_response(
                    '{"relevant": true, "key_findings": "Found Redis failover details", "follow_up_query": null}'
                ),
            ]
        )

        mock_synth_client.chat.completions.create = AsyncMock(
            return_value=_mock_chat_response("The auth service issue was caused by a Redis failover.", tokens=200)
        )

        orchestrator = AgentOrchestrator(session=mock_session)
        result = await orchestrator.run(
            question="What happened with auth?",
            user_id="U_TEST",
            channel_id="C_TEST",
        )

        # Retrieval should have been called 3 times:
        # 1 for the original sub-query + 1 follow-up = 2 retrieval calls
        # But each gets a reasoning call too, so 2 reasoning calls
        assert mock_retrieval.search.call_count == 2
        assert "Redis failover" in result.reasoning_trace[1]
