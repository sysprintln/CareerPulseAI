import enum
import uuid
from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Index,
    Integer,
    JSON,
    String,
    Text,
    create_engine,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    sessionmaker,
)

from config import settings


def normalize_database_url(url: str) -> str:
    """Ensure SQLAlchemy uses psycopg (v3) rather than defaulting to psycopg2."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


# --- Enums for Strict Type Safety ---
class ContentCategory(str, enum.Enum):
    AI_NEWS = "ai_news"
    AI_JOBS = "ai_jobs"
    AI_SCAM = "ai_scam"
    TECH_MEME = "tech_meme"


class PostStatus(str, enum.Enum):
    DRAFTING = "drafting"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    PUBLISHED = "published"
    REJECTED = "rejected"


# --- Declarative Base ---
class Base(DeclarativeBase):
    pass


# --- 1. Posts & HITL Thread Tracking Table ---
class Post(Base):
    __tablename__ = "posts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Maps directly to LangGraph's configurable thread_id
    thread_id: Mapped[str] = mapped_column(
        String(128), unique=True, index=True, nullable=False
    )
    category: Mapped[ContentCategory] = mapped_column(
        Enum(ContentCategory, name="content_category_enum"),
        index=True,
        nullable=False,
    )
    source_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    source_tldr: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Draft Content & Meme Paths
    draft_text: Mapped[str] = mapped_column(Text, nullable=False)
    meme_template_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    meme_local_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    meme_top_text: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    meme_bottom_text: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Human-in-the-Loop Feedback & Status
    human_feedback_history: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    revision_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[PostStatus] = mapped_column(
        Enum(PostStatus, name="post_status_enum"),
        default=PostStatus.DRAFTING,
        index=True,
        nullable=False,
    )

    # LinkedIn Publish Metadata & Semantic Deduplication Vector (384 dims for all-MiniLM-L6-v2)
    linkedin_urn: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reddit_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    published_linkedin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    published_reddit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    embedding: Mapped[Optional[List[float]]] = mapped_column(Vector(384), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


# --- 2. Seen Sources & TL;DR Semantic Cache Table ---
class SeenSource(Base):
    __tablename__ = "seen_sources"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    url_hash: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    category: Mapped[ContentCategory] = mapped_column(
        Enum(ContentCategory, name="content_category_enum"), nullable=False
    )
    # Stores the 5-bullet Gemini/Groq TL;DR summary to save context window tokens
    tldr_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    embedding: Mapped[Optional[List[float]]] = mapped_column(Vector(384), nullable=True)
    scraped_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


# --- 3. Classic Meme Templates & Visual Bounding Box Coordinates ---
class MemeTemplate(Base):
    __tablename__ = "meme_templates"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g., "drake_hotline"
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    imgflip_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # Stores list of bounding boxes from your React Visual Editor:
    # [{"label": "top", "x": 350, "y": 50, "w": 320, "h": 220}, ...]
    box_coordinates_json: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


# --- 4. Viral Style Examples (RAG Few-Shot Store) ---
class ViralStyleExample(Base):
    __tablename__ = "viral_style_examples"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    category: Mapped[ContentCategory] = mapped_column(
        Enum(ContentCategory, name="content_category_enum"),
        index=True,
        nullable=False,
    )
    hook_style: Mapped[str] = mapped_column(
        String(128), nullable=False
    )  # e.g., "contrarian", "warning"
    post_text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[List[float]] = mapped_column(Vector(384), nullable=False)


# --- HNSW Vector Indexes for Cosine Similarity Search in pgvector ---
Index(
    "ix_posts_embedding_hnsw",
    Post.embedding,
    postgresql_using="hnsw",
    postgresql_with={"m": 16, "ef_construction": 64},
    postgresql_ops={"embedding": "vector_cosine_ops"},
)

Index(
    "ix_viral_examples_embedding_hnsw",
    ViralStyleExample.embedding,
    postgresql_using="hnsw",
    postgresql_with={"m": 16, "ef_construction": 64},
    postgresql_ops={"embedding": "vector_cosine_ops"},
)


# --- Database Engine & Session Factory ---
raw_database_url = getattr(settings, "sqlalchemy_database_url", None) or settings.DATABASE_URL
if not raw_database_url:
    raise ValueError("Database URL is not configured in settings.")

database_url = normalize_database_url(raw_database_url)

engine = create_engine(
    database_url,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def init_db() -> None:
    """Creates all tables and HNSW pgvector indexes if they don't exist."""
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE posts ADD COLUMN IF NOT EXISTS reddit_url VARCHAR(1024)"))
        connection.execute(text("ALTER TABLE posts ADD COLUMN IF NOT EXISTS published_linkedin BOOLEAN NOT NULL DEFAULT FALSE"))
        connection.execute(text("ALTER TABLE posts ADD COLUMN IF NOT EXISTS published_reddit BOOLEAN NOT NULL DEFAULT FALSE"))
        connection.execute(text(
            "UPDATE posts SET published_linkedin = TRUE "
            "WHERE status = 'PUBLISHED' AND linkedin_urn IS NOT NULL AND published_linkedin = FALSE"
        ))


def get_db() -> Generator[Session, None, None]:
    """FastAPI Dependency for DB Sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
