import logging
import math
from functools import lru_cache
from typing import List

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from sqlalchemy import text
from sqlalchemy.orm import Session

from config import settings
from db.models import ContentCategory

logger = logging.getLogger("Vector_Store")


def _normalize_l2(vector: List[float]) -> List[float]:
    """Normalizes a vector to unit length for accurate cosine distance."""
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0.0:
        return vector
    return [x / norm for x in vector]


@lru_cache(maxsize=1)
def get_embedding_model() -> GoogleGenerativeAIEmbeddings:
    """Lazy-loads and caches the Gemini embedding client using app settings."""
    if not settings.EMBEDDING_MODEL or not settings.EMBEDDING_MODEL.strip():
        raise ValueError("settings.EMBEDDING_MODEL must be configured.")

    if settings.EMBEDDING_DIM <= 0:
        raise ValueError(f"settings.EMBEDDING_DIM must be greater than 0, got {settings.EMBEDDING_DIM}")

    logger.info(
        "Initializing Gemini embedding model (%s, dim=%d)...",
        settings.EMBEDDING_MODEL,
        settings.EMBEDDING_DIM,
    )
    model = GoogleGenerativeAIEmbeddings(
        model=settings.EMBEDDING_MODEL,
        google_api_key=settings.GOOGLE_API_KEY,
    )
    logger.info("Gemini embedding model initialized successfully.")
    return model


def get_embedding(text_to_embed: str) -> List[float]:
    """Generates a normalized dense vector for the input text via Gemini Embeddings."""
    raw_vector = get_embedding_model().embed_query(
        text_to_embed,
        output_dimensionality=settings.EMBEDDING_DIM,
    )
    return _normalize_l2(raw_vector)


def get_style_examples(
    db: Session,
    category: ContentCategory,
    topic_tldr: str,
    limit: int = 2,
) -> List[str]:
    """
    Runs a cosine similarity vector search against `viral_style_examples` via pgvector
    and returns the top matching posts for few-shot prompting.
    """
    if not topic_tldr or not topic_tldr.strip():
        return []

    try:
        query_vector = get_embedding(topic_tldr)
        vector_literal = f"[{','.join(map(str, query_vector))}]"

        stmt = text("""
            SELECT post_text
            FROM viral_style_examples
            WHERE category = :category
            ORDER BY embedding <=> CAST(:vector AS vector) ASC
            LIMIT :limit
        """)

        rows = db.execute(
            stmt,
            {
                "vector": vector_literal,
                # SQLAlchemy's Enum stores member names unless configured with
                # values_callable, so bind the database representation here.
                "category": category.name,
                "limit": limit,
            },
        ).scalars().all()

        return list(rows)

    except Exception:
        logger.exception(
            "Failed to query style examples via pgvector for category=%s",
            category.value,
        )
        return []
