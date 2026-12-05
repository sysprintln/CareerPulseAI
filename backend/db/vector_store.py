import logging
import math
from functools import lru_cache
from typing import List

from fastembed import TextEmbedding
from sqlalchemy import text
from sqlalchemy.orm import Session

from config import settings
from db.models import ContentCategory

logger = logging.getLogger("Vector_Store")


@lru_cache(maxsize=1)
def get_embedding_model() -> TextEmbedding:
    """Load and cache a local ONNX embedding model without a hosted API call."""
    # Intentionally ignore EMBEDDING_MODEL from environment: existing deployments may
    # still set the former Gemini model name, which FastEmbed cannot resolve.
    local_model_name = "sentence-transformers/all-MiniLM-L6-v2"

    if settings.EMBEDDING_DIM != 384:
        raise ValueError(
            "all-MiniLM-L6-v2 returns 384-dimensional vectors; "
            f"EMBEDDING_DIM is {settings.EMBEDDING_DIM}."
        )

    logger.info(
        "Loading local ONNX embedding model (%s, dim=%d); first use may download model files.",
        local_model_name,
        settings.EMBEDDING_DIM,
    )
    model = TextEmbedding(model_name=local_model_name)
    logger.info("Local ONNX embedding model loaded successfully | model=%s", local_model_name)
    return model


def _normalize_l2(vector: List[float]) -> List[float]:
    """Normalizes a vector to unit length for accurate cosine distance."""
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0.0:
        return vector
    return [x / norm for x in vector]


def get_embedding(text_to_embed: str) -> List[float]:
    """Generate a normalized 384-dimensional vector using the local ONNX model."""
    raw_vector = next(get_embedding_model().embed([text_to_embed])).tolist()
    if len(raw_vector) != settings.EMBEDDING_DIM:
        raise ValueError(
            f"Embedding model returned {len(raw_vector)} dimensions; "
            f"expected {settings.EMBEDDING_DIM}."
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
