"""
Async database engine and session management.

SQLAlchemy's async engine uses asyncpg under the hood — a fast, pure-Python
PostgreSQL driver. The `async_sessionmaker` creates sessions that work with
`async with` syntax:

    async with get_session() as session:
        result = await session.execute(select(Document))

Key concepts:
- Engine: manages the connection pool (reuses DB connections efficiently)
- Session: a unit of work — groups your queries into a transaction
- We use a context manager so sessions auto-commit on success, auto-rollback on error
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.config import settings

# Create the async engine — this manages a pool of DB connections.
# echo=True logs all SQL queries (useful for debugging, disable in prod).
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_size=5,
    max_overflow=10,
)

# Session factory — creates new sessions. expire_on_commit=False prevents
# SQLAlchemy from lazily re-fetching attributes after commit (which doesn't
# work in async mode).
async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that provides a database session per request."""
    async with async_session() as session:
        async with session.begin():
            yield session
