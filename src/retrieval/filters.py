"""
Pinecone metadata filter builders.

Pinecone supports filtering vectors by metadata BEFORE similarity comparison.
This is more efficient than fetching top-K and filtering after, because
Pinecone can skip irrelevant vectors entirely during the search.

Filter syntax uses a dict format:
    {"doc_type": {"$eq": "postmortem"}}                  # single filter
    {"$and": [{"doc_type": ...}, {"service": ...}]}      # combined filters

See: https://docs.pinecone.io/guides/data/filter-with-metadata
"""


def build_pinecone_filter(
    doc_type: str | None = None,
    service: str | None = None,
) -> dict | None:
    """
    Build a Pinecone metadata filter from optional parameters.

    Returns None if no filters are specified (search all vectors).

    Args:
        doc_type: Filter to a specific document type (postmortem, runbook, etc.)
        service: Filter to a specific service name (payments, auth, etc.)

    Returns:
        Pinecone filter dict, or None for unfiltered search
    """
    conditions: list[dict] = []

    if doc_type:
        conditions.append({"doc_type": {"$eq": doc_type}})

    if service:
        conditions.append({"service": {"$eq": service}})

    if not conditions:
        return None

    if len(conditions) == 1:
        return conditions[0]

    # Multiple filters: combine with $and
    return {"$and": conditions}
