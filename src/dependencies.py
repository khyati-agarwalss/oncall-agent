"""
Shared FastAPI dependencies.

FastAPI's dependency injection lets you declare "this endpoint needs
a database session" and FastAPI handles creating and cleaning it up.

Usage in an endpoint:
    @router.get("/items")
    async def get_items(session: AsyncSession = Depends(get_session)):
        ...

The session is created before the endpoint runs and closed after.
"""

# Re-export from db.session for convenience.
# Endpoints can import from either location.
from src.db.session import get_session

__all__ = ["get_session"]
