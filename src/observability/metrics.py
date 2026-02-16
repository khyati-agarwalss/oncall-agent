"""
Prometheus metrics for monitoring and alerting.

HOW PROMETHEUS WORKS (portfolio talking point):
1. Your app exposes a /metrics endpoint with metrics in a specific text format
2. Prometheus server scrapes this endpoint every 15-30 seconds
3. Grafana reads from Prometheus and renders dashboards
4. AlertManager fires alerts when metrics cross thresholds

FOUR METRIC TYPES:
- Counter: only goes up (total queries, total errors)
- Histogram: measures distribution (latency — what % of queries take >5s?)
- Gauge: goes up and down (active connections, queue depth)
- Summary: like histogram but calculated client-side (rarely used)

We expose these metrics:
- oncall_queries_total — how many questions have been asked
- oncall_query_duration_seconds — how long answers take (histogram)
- oncall_retrieval_chunks_total — how many chunks are retrieved per query
- oncall_openai_tokens_total — total tokens consumed (for cost tracking)
- oncall_ingestion_documents_total — how many documents have been ingested
"""

from prometheus_client import Counter, Histogram, make_asgi_app

# ─── Counters (monotonically increasing) ─────────────────────────
QUERIES_TOTAL = Counter(
    "oncall_queries_total",
    "Total number of queries processed",
    ["status"],  # labels: "success" or "error"
)

INGESTION_TOTAL = Counter(
    "oncall_ingestion_documents_total",
    "Total number of documents ingested",
)

OPENAI_TOKENS_TOTAL = Counter(
    "oncall_openai_tokens_total",
    "Total OpenAI tokens consumed",
    ["model"],  # label: "gpt-4o", "text-embedding-3-small"
)

# ─── Histograms (distribution of values) ─────────────────────────
QUERY_DURATION = Histogram(
    "oncall_query_duration_seconds",
    "Time taken to answer a query",
    buckets=[0.5, 1, 2, 3, 5, 8, 13, 21, 30],  # Fibonacci-ish buckets up to 30s
)

RETRIEVAL_CHUNKS = Histogram(
    "oncall_retrieval_chunks_total",
    "Number of chunks retrieved per query",
    buckets=[0, 1, 3, 5, 8, 10, 15, 20],
)


def create_metrics_app():
    """
    Create an ASGI app that serves the /metrics endpoint.

    Mount this in FastAPI:
        app.mount("/metrics", create_metrics_app())

    Then Prometheus scrapes: GET http://your-app:8000/metrics
    """
    return make_asgi_app()
