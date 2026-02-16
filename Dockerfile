# Stage 1: Install dependencies (cached unless pyproject.toml changes)
FROM python:3.12-slim AS base

WORKDIR /app

# Install system deps needed by asyncpg
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
RUN pip install --no-cache-dir .

# Stage 2: Copy application code (rebuilds on every code change, but fast)
FROM base AS production

COPY alembic.ini .
COPY alembic/ alembic/
COPY src/ src/

EXPOSE 8000

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
