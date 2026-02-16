# OnCall Knowledge Agent

An agentic Slack bot that answers on-call engineers' questions by searching a knowledge base of incident postmortems, runbooks, and Slack conversations — with cited, contextual answers.

**Not a simple RAG chatbot.** The agent decomposes questions into sub-queries, evaluates retrieval results, adaptively refines its search strategy, and synthesizes answers with source citations.

## Architecture

```
Engineer @mentions bot in Slack
        │
        ▼
  Slack Bolt (Socket Mode / Events API)
        │
        ▼
  ┌─── Agent Orchestrator ───────────────────────────┐
  │                                                    │
  │  1. PLAN    → GPT-4o decomposes question into      │
  │               1-3 targeted sub-queries             │
  │                                                    │
  │  2. RETRIEVE → Embed query → Pinecone similarity   │
  │               search → hydrate from PostgreSQL     │
  │                                                    │
  │  3. REASON  → Evaluate results, decide if          │
  │               follow-up search needed              │
  │                                                    │
  │  4. SYNTHESIZE → Generate cited answer with        │
  │                  token budgeting                    │
  └────────────────────────────────────────────────────┘
        │
        ▼
  Slack Block Kit response with citations + performance stats
```

## Tech Stack

| Component | Technology | Why |
|---|---|---|
| Web framework | FastAPI | Async-native, perfect for Slack + LLM calls |
| Slack SDK | Slack Bolt (async) | Official SDK, handles auth/retries/ack |
| LLM | OpenAI GPT-4o | Best quality for structured output |
| Embeddings | text-embedding-3-small | Cost-effective, 1536 dims |
| Vector DB | Pinecone | Managed, free tier, fast similarity search |
| Database | PostgreSQL + async SQLAlchemy | Full text storage, audit logs, migrations |
| Task queue | ARQ + Redis | Async-native background ingestion |
| Observability | structlog + Prometheus | JSON logs + metrics endpoint |
| Containerization | Docker Compose | One-command startup for the full stack |

## Quick Start

### Prerequisites
- Docker and Docker Compose
- OpenAI API key ([get one](https://platform.openai.com/api-keys))
- Pinecone API key ([get one](https://app.pinecone.io))
- Slack app tokens ([create an app](https://api.slack.com/apps))

### Setup

```bash
# Clone the repo
git clone https://github.com/YOUR_USERNAME/oncall-agent.git
cd oncall-agent

# Configure environment
cp .env.example .env
# Edit .env with your API keys

# Start all services
make up

# Run database migrations
make migrate

# Ingest sample data
curl -X POST http://localhost:8000/api/ingest/sync \
  -H "Content-Type: application/json" \
  -d '{"path": "/app/sample_data"}'
```

Now @mention your bot in Slack: `@OnCallBot why is the payments service returning 503 errors?`

### Slack App Setup

1. Go to [api.slack.com/apps](https://api.slack.com/apps) → Create New App → From scratch
2. **OAuth & Permissions** → Add scopes: `app_mentions:read`, `chat:write`, `channels:history`, `commands`
3. **Socket Mode** → Enable, create an App-Level Token (xapp-...) with `connections:write`
4. **Event Subscriptions** → Enable, subscribe to `app_mention`
5. **Install to Workspace** → Copy the Bot User OAuth Token (xoxb-...)
6. Add tokens to your `.env` file

## Design Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Chunk size | 400 tokens, 50-token overlap | Sweet spot for incident docs — enough to capture a root cause paragraph, small enough for precise retrieval |
| Context headers | Prepend `[Postmortem: Title \| Service: X]` to chunks | Gives the embedding model extra signal, dramatically improves retrieval quality |
| Token budgeting | 6000 token cap on context | More context ≠ better answers. Caps cost and keeps synthesis focused |
| Agent loop bound | Max 5 retrieval iterations | Prevents runaway API calls while allowing adaptive search refinement |
| Background queue | ARQ (not Celery) | Async-native, minimal config, same Redis dependency |
| Full text in Postgres | Not in Pinecone metadata | Pinecone metadata has size limits. Postgres is queryable and unlimited |

## What Makes This "Agentic" (Not Just RAG)

| Simple RAG | This Agent |
|---|---|
| Embed question → search → LLM answer | **Plans** its search strategy via query decomposition |
| Single retrieval pass | **Evaluates** intermediate results and **adapts** with follow-up searches |
| No reasoning trace | Logs the full **reasoning chain** for debugging and evaluation |
| Fixed context window | **Budgets tokens** — drops low-relevance chunks to control cost and quality |
| Stateless | **Persists every Q&A** to QueryLog for continuous improvement |

## Project Structure

```
oncall-agent/
├── src/
│   ├── main.py              # FastAPI app + Slack lifecycle
│   ├── config.py             # Pydantic Settings (env vars)
│   ├── slack_app.py          # Slack Bolt AsyncApp
│   ├── agent/                # THE CORE
│   │   ├── orchestrator.py   # Plan → Retrieve → Reason → Synthesize loop
│   │   ├── planner.py        # Query decomposition via GPT-4o
│   │   ├── synthesizer.py    # Answer generation with citations
│   │   └── prompts.py        # All LLM prompt templates
│   ├── ingestion/            # Document → chunks → vectors
│   │   ├── parsers.py        # Markdown + Slack export parsers
│   │   ├── chunker.py        # Recursive text splitter with tiktoken
│   │   ├── embedder.py       # OpenAI batch embedding
│   │   └── service.py        # Ingestion orchestrator
│   ├── retrieval/            # Vector search + hydration
│   │   ├── service.py        # Pinecone search → Postgres hydration
│   │   └── filters.py        # Metadata filter builders
│   ├── db/                   # Database layer
│   │   ├── models.py         # Document, Chunk, QueryLog models
│   │   └── session.py        # Async SQLAlchemy engine
│   ├── slack/                # Slack integration
│   │   ├── handlers.py       # Event handlers (app_mention)
│   │   ├── formatters.py     # Block Kit response builders
│   │   └── middleware.py      # Rate limiting
│   ├── tasks/                # Background processing
│   │   └── worker.py         # ARQ worker for async ingestion
│   └── observability/        # Production readiness
│       ├── logging.py        # Structured logging (structlog)
│       └── metrics.py        # Prometheus metrics
├── tests/
│   ├── unit/                 # Fast, no external deps
│   └── integration/          # With DB, mocked APIs
├── sample_data/              # Demo postmortems + runbooks
├── docker-compose.yml        # Full stack: app + worker + postgres + redis
└── .github/workflows/ci.yml  # Lint + typecheck + test
```

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Health check (used by Docker + load balancers) |
| `/api/ingest` | POST | Enqueue documents for background ingestion |
| `/api/ingest/sync` | POST | Synchronous ingestion (for testing) |
| `/api/search` | POST | Search knowledge base (debug retrieval quality) |
| `/metrics` | GET | Prometheus metrics |
| `/slack/events` | POST | Slack Events API (production mode) |

## Running Tests

```bash
make test          # Run all tests with coverage
make lint          # Ruff linter + format check
```

## Future Improvements

- **Cross-encoder reranking** — add Cohere Rerank or a local cross-encoder to improve retrieval precision beyond cosine similarity
- **Feedback loop** — thumbs up/down reactions on bot answers, stored in QueryLog for prompt tuning
- **Automated Slack ingestion** — scheduled job to ingest new incident channels automatically
- **Eval harness** — RAGAS-based evaluation pipeline to measure retrieval quality and answer faithfulness
- **Multi-turn conversations** — maintain context across follow-up questions in the same thread

## License

MIT
