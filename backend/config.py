from pathlib import Path
from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve backend root directory regardless of current working directory
BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
ENV_PATH = next(
    (path for path in (PROJECT_ROOT / ".env", BACKEND_DIR / ".env") if path.exists()),
    PROJECT_ROOT / ".env",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # PostgreSQL + pgvector
    POSTGRES_USER: str = "admin"
    POSTGRES_PASSWORD: str = "admin_123"
    POSTGRES_DB: str = "linkedin"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432

    # Optional explicit overrides; fall back to computed URLs if unset in .env
    DATABASE_URL: str | None = None
    LANGGRAPH_CHECKPOINT_DB_URL: str | None = None

    # Redis Cache & Rate Limiter
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_URL: str = "redis://localhost:6379/0"

    # LinkedIn OAuth2
    LINKEDIN_CLIENT_ID: str = ""
    LINKEDIN_CLIENT_SECRET: str = ""
    LINKEDIN_ACCESS_TOKEN: str = ""
    LINKEDIN_AUTHOR_URN: str = ""
    LINKEDIN_REDIRECT_URI: str = "http://localhost:8000/auth/linkedin/callback"
    FRONTEND_URL: str = "http://localhost:3000"

    # Reddit publishing via the Devvit external-endpoint bridge
    DEVVIT_REDDIT_ENDPOINT: str = ""
    DEVVIT_REDDIT_MANAGED_TOKEN: str = ""
    REDDIT_SUBREDDIT: str = ""

    # Google OAuth and private-app access control
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/auth/google/callback"
    GOOGLE_ALLOWED_EMAILS: str = ""
    AUTH_COOKIE_SECURE: bool = False

    # Free LLM APIs
    GROQ_API_KEY: str = ""
    GOOGLE_API_KEY: str = ""

    # Rate Limit Defaults (Free Tier Protection)
    GROQ_RPM_LIMIT: int = 15    # Max 15 requests per 60s on free tier
    GEMINI_RPM_LIMIT: int = 15  # Max 15 requests per 60s on free tier
    LOG_LEVEL: str = "INFO"

    # LLM Model Names
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"

    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_DIM: int = 384


    @computed_field
    @property
    def sqlalchemy_database_url(self) -> str:
        """SQLAlchemy connection URL using the psycopg v3 driver."""
        if self.DATABASE_URL:
            return self.DATABASE_URL
        return (
            f"postgresql+psycopg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @computed_field
    @property
    def psycopg_database_url(self) -> str:
        """Standard PostgreSQL URL for psycopg.connect() and LangGraph checkpointer."""
        database_url = self.LANGGRAPH_CHECKPOINT_DB_URL or self.DATABASE_URL
        if not database_url:
            database_url = (
                f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
                f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            )

        # Psycopg expects the standard PostgreSQL scheme, not SQLAlchemy's
        # driver-qualified URL scheme.
        for sqlalchemy_scheme in ("postgresql+psycopg://", "postgresql+psycopg2://"):
            if database_url.startswith(sqlalchemy_scheme):
                return database_url.replace(sqlalchemy_scheme, "postgresql://", 1)
        return database_url


settings = Settings()
