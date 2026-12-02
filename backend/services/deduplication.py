import logging
from sqlalchemy import text
from sqlalchemy.orm import Session

from db.vector_store import get_embedding

logger = logging.getLogger("Deduplication")

DEFAULT_SIMILARITY_THRESHOLD = 0.85


def is_semantically_duplicate(
    db: Session,
    new_tldr_text: str,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> bool:
    """
    Checks whether `new_tldr_text` is semantically close to an already-seen source
    in `seen_sources` using pgvector cosine distance.
    """
    if not new_tldr_text or not new_tldr_text.strip():
        return False

    if not 0.0 <= similarity_threshold <= 1.0:
        raise ValueError("similarity_threshold must be between 0.0 and 1.0")

    try:
        distance_threshold = 1.0 - similarity_threshold
        new_vector = get_embedding(new_tldr_text)
        vector_literal = f"[{','.join(map(str, new_vector))}]"

        stmt = text("""
            SELECT title, embedding <=> CAST(:vector AS vector) AS distance
            FROM seen_sources
            WHERE embedding <=> CAST(:vector AS vector) <= :threshold
            ORDER BY distance ASC
            LIMIT 1
        """)

        row = db.execute(
            stmt,
            {
                "vector": vector_literal,
                "threshold": distance_threshold,
            },
        ).mappings().first()

        if row is not None:
            logger.warning(
                "Semantic duplicate detected; matches '%s' (distance=%.4f, similarity=%.4f).",
                row["title"],
                row["distance"],
                1.0 - float(row["distance"]),
            )
            return True

        return False

    except ValueError:
        raise
    except Exception:
        logger.exception("Deduplication vector check failed.")
        return False