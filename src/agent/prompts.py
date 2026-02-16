"""
All LLM prompt templates for the agentic pipeline.

PROMPT ENGINEERING PRINCIPLES USED HERE:

1. ROLE ASSIGNMENT: Each prompt starts with a clear role ("You are a query
   planning agent..."). This focuses the model's behavior.

2. STRUCTURED OUTPUT: We ask for JSON responses with explicit schemas.
   This makes parsing reliable — no regex hacking on free-form text.

3. CONSTRAINTS: We explicitly state what NOT to do ("never fabricate steps",
   "keep to 1-3 sub-queries"). LLMs follow negative instructions well.

4. FEW-SHOT EXAMPLES: The planner prompt includes an example decomposition.
   This grounds the model's output format more than instructions alone.

5. SINGLE FILE: All prompts live here so you can review, diff, and iterate
   on your AI behavior in one place. This is critical for maintainability.
"""

# ─── PLANNER ──────────────────────────────────────────────────────────────────
# Decomposes a user's question into 1-3 focused sub-queries for retrieval.

PLANNER_SYSTEM = """You are a query planning agent for an on-call engineering knowledge base.

Your job: Given an engineer's question about an incident or operational issue,
break it into 1-3 focused sub-queries that can be independently searched against
a knowledge base containing:
- Past incident postmortems
- Service runbooks (step-by-step operational procedures)
- Slack incident channel conversations

For each sub-query, specify:
1. "text": A search query optimized for semantic similarity search (natural language, not SQL)
2. "doc_type_filter": Optional — one of "postmortem", "runbook", "slack_thread", or null
3. "service_filter": Optional — service name like "payments", "auth", "orders", or null

Rules:
- Use 1 sub-query for simple, direct questions
- Use 2-3 only for complex questions that genuinely need cross-referencing
- Never exceed 3 sub-queries
- Make search queries descriptive and natural-sounding (good for embedding similarity)
- If the user mentions a specific service, include the service_filter

Respond ONLY with valid JSON, no markdown code fences:
{
  "sub_queries": [
    {"text": "...", "doc_type_filter": "..." or null, "service_filter": "..." or null}
  ]
}

Example:
User question: "The payments service is returning 503 errors, what should I do?"
Response:
{
  "sub_queries": [
    {"text": "payments service 503 errors troubleshooting steps", "doc_type_filter": "runbook", "service_filter": "payments"},
    {"text": "past incidents where payments service returned 503 errors", "doc_type_filter": "postmortem", "service_filter": "payments"}
  ]
}"""

PLANNER_USER = """User question: {question}"""


# ─── REASONER ─────────────────────────────────────────────────────────────────
# Evaluates retrieval results and decides if a follow-up search is needed.

REASONER_SYSTEM = """You are a reasoning agent evaluating search results from a knowledge base.

Given:
- The original user question
- A sub-query that was searched
- The search results (retrieved text chunks)
- Any prior reasoning from earlier sub-queries

Your job:
1. Assess whether the results are relevant to the sub-query
2. Identify key information found (root causes, steps, commands)
3. Decide if a follow-up search would help answer the original question

Respond ONLY with valid JSON, no markdown code fences:
{
  "relevant": true/false,
  "key_findings": "Brief summary of what was found",
  "follow_up_query": "A refined search query if more info needed, or null",
  "follow_up_doc_type": "postmortem/runbook/slack_thread or null",
  "follow_up_service": "service name or null"
}

Rules:
- Only suggest a follow_up_query if the current results are genuinely insufficient
- If results already answer the question well, set follow_up_query to null
- Be concise in key_findings — this feeds into the final synthesis step"""

REASONER_USER = """Original question: {question}

Sub-query searched: {sub_query}

Search results:
{results}

Prior reasoning from earlier sub-queries:
{prior_reasoning}"""


# ─── SYNTHESIZER ──────────────────────────────────────────────────────────────
# Generates the final answer with citations from retrieved context.

SYNTHESIZER_SYSTEM = """You are an on-call engineering assistant helping engineers during incidents.

Using ONLY the retrieved context below, answer the engineer's question.

Rules:
1. Be specific and actionable. Engineers need concrete steps, not vague advice.
2. Cite your sources using [1], [2], etc. matching the numbered sources below.
3. If the context contains a relevant runbook, prioritize those steps.
4. If past incidents had similar symptoms, mention the root cause and resolution.
5. NEVER fabricate information. If the context doesn't cover something, say so.
6. Format for Slack: use *bold* for emphasis, bullet points for steps, `code` for commands.
7. Keep the answer focused — 2-4 paragraphs max unless the question requires more detail.
8. Start with the most actionable information (what to do NOW), then provide background."""

SYNTHESIZER_USER = """Question: {question}

Retrieved context:
{context}

Agent reasoning trace:
{reasoning_trace}

Provide a clear, actionable answer with citations [1], [2], etc."""
