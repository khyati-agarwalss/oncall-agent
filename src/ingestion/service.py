"""
Ingestion service — orchestrates the full document ingestion pipeline.

Flow:
    Raw file → Parser → Chunker → Embedder → Persist (Postgres + Pinecone)

This is the "glue" layer. Each step is handled by a specialist module:
- parsers.py handles format-specific extraction
- chunker.py handles text splitting
- embedder.py handles OpenAI API calls
- This file coordinates them and handles persistence
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

from pinecone import Pinecone
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.db.models import Chunk, Document
from src.ingestion.chunker import chunk_text
from src.ingestion.embedder import embed_texts
from src.ingestion.parsers import ParsedDocument, parse_file

# Initialize Pinecone client
_pc = Pinecone(api_key=settings.PINECONE_API_KEY)
_index = _pc.Index(settings.PINECONE_INDEX_NAME)

# Pinecone upsert batch size
_PINECONE_BATCH = 100


async def ingest_file(file_path: Path, session: AsyncSession) -> Document:
    """
    Ingest a single file into the knowledge base.

    Steps:
    1. Parse the file to extract clean text + metadata
    2. Chunk the text into ~400-token pieces with overlap
    3. Embed all chunks via OpenAI
    4. Store the Document + Chunks in Postgres
    5. Upsert vectors + metadata to Pinecone

    Returns the created Document ORM object.
    """
    # --- Step 1: Parse ---
    parsed = parse_file(file_path)

    # --- Step 2: Chunk ---
    chunks = chunk_text(
        text=parsed.content,
        title=parsed.title,
        doc_type=parsed.doc_type.value,
        metadata=parsed.metadata,
    )

    if not chunks:
        raise ValueError(f"No chunks generated from {file_path}")

    # --- Step 3: Embed ---
    chunk_texts = [c.content for c in chunks]
    embeddings = await embed_texts(chunk_texts)

    # --- Step 4: Persist to Postgres ---
    doc = Document(
        title=parsed.title,
        doc_type=parsed.doc_type,
        source_url=parsed.source_url,
        raw_content=parsed.content,
        metadata_json=parsed.metadata,
        chunk_count=len(chunks),
    )
    session.add(doc)
    await session.flush()  # assigns doc.id without committing

    chunk_models: list[Chunk] = []
    for chunk in chunks:
        pinecone_id = f"{doc.id}_{chunk.chunk_index}"
        chunk_model = Chunk(
            document_id=doc.id,
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            pinecone_id=pinecone_id,
            token_count=chunk.token_count,
        )
        chunk_models.append(chunk_model)
        session.add(chunk_model)

    # Flush Postgres BEFORE Pinecone upsert. This ensures DB rows exist
    # before vectors reference them. If Postgres fails here, no orphaned
    # vectors are created in Pinecone.
    await session.flush()

    # --- Step 5: Upsert to Pinecone ---
    vectors = []
    for chunk, chunk_model, embedding in zip(chunks, chunk_models, embeddings):
        vectors.append({
            "id": chunk_model.pinecone_id,
            "values": embedding,
            "metadata": {
                "document_id": str(doc.id),
                "doc_type": parsed.doc_type.value,
                "service": parsed.metadata.get("service", "unknown"),
                "title": parsed.title,
                "chunk_index": chunk.chunk_index,
            },
        })

    # Upsert in batches (Pinecone recommends ≤100 vectors per call)
    for i in range(0, len(vectors), _PINECONE_BATCH):
        batch = vectors[i : i + _PINECONE_BATCH]
        try:
            _index.upsert(vectors=batch)
        except Exception:
            logger.error(f"Pinecone upsert failed for batch starting at {i}", exc_info=True)
            raise

    return doc


async def ingest_directory(dir_path: Path, session: AsyncSession) -> list[Document]:
    """
    Ingest all supported files in a directory.

    Walks through the directory, ingests each .md and .json file.
    Returns list of created Documents.
    """
    docs: list[Document] = []
    supported = {".md", ".markdown", ".json"}

    for file_path in sorted(dir_path.rglob("*")):
        if file_path.suffix in supported and file_path.is_file():
            doc = await ingest_file(file_path, session)
            docs.append(doc)

    return docs
