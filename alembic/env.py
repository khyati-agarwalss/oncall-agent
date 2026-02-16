"""
Alembic environment configured for async SQLAlchemy.

When you run `alembic revision --autogenerate -m "add users table"`,
Alembic compares your models (Base.metadata) against the current DB schema
and generates a migration file with the diff.

When you run `alembic upgrade head`, it applies all pending migrations.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from src.config import settings
from src.db.models import Base  # This import is critical — Alembic reads Base.metadata

# Standard Alembic logging setup
config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Tell Alembic about our models so it can autogenerate migrations
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Generate SQL without connecting to the DB (for review before applying)."""
    context.configure(
        url=settings.DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations against a live database using our async engine."""
    connectable = create_async_engine(settings.DATABASE_URL)

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
