"""
Application configuration via environment variables.

Uses pydantic-settings to read from .env file and validate all config at startup.
If a required variable is missing, the app fails immediately with a clear error
instead of crashing later with a cryptic KeyError.

Usage anywhere in the app:
    from src.config import settings
    print(settings.OPENAI_API_KEY)
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    # --- FastAPI ---
    APP_NAME: str = "OnCall Knowledge Agent"
    DEBUG: bool = False

    # --- Database ---
    DATABASE_URL: str = "postgresql+asyncpg://oncall:oncall@localhost:5432/oncall"

    # --- Redis (used by ARQ background worker) ---
    REDIS_URL: str = "redis://localhost:6379/0"

    # --- OpenAI ---
    OPENAI_API_KEY: str
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"
    OPENAI_CHAT_MODEL: str = "gpt-4o"

    # --- Pinecone ---
    PINECONE_API_KEY: str
    PINECONE_INDEX_NAME: str = "oncall-knowledge"

    # --- Slack ---
    SLACK_BOT_TOKEN: str  # xoxb-...
    SLACK_APP_TOKEN: str = ""  # xapp-... (only needed for Socket Mode)
    SLACK_SIGNING_SECRET: str = ""
    SLACK_SOCKET_MODE: bool = True  # True for local dev, False for prod Events API


# Singleton — import this everywhere
settings = Settings()  # type: ignore[call-arg]
