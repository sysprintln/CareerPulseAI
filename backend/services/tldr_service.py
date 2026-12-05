import asyncio
import logging
from langchain_core.messages import HumanMessage
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agents.llm_wrapper import get_llm_factory
from cache.redis_client import redis_cache
from config import settings
from db.models import ContentCategory, SeenSource
from db.vector_store import get_embedding

logger = logging.getLogger("TLDR_Service")

MAX_CONTENT_CHARS = 8000

SYSTEM_PROMPT = (
    "You are an expert technical editor. Summarize the provided technical article into exactly 5 "
    "dense, factual bullet points. Exclude opinions, advertisements, fluff, or generic greetings. "
    "Focus on exact numbers, code implementations, model details, or technical metrics."
)


async def generate_tldr_and_check_db(
    db: Session,
    url: str,
    title: str,
    raw_content: str,
    category: ContentCategory,
) -> SeenSource:
    """
    Checks if the URL already exists in `seen_sources`. If not, generates a dense
    5-bullet TL;DR, embeds it, and persists the record to PostgreSQL.
    """
    url_hash = redis_cache.hash_url(url)

    # 1. Avoid duplicate LLM calls if this URL was already processed
    existing = db.query(SeenSource).filter(SeenSource.url_hash == url_hash).first()
    if existing:
        logger.info("URL already exists in seen_sources (hash=%s), skipping LLM.", url_hash)
        return existing

    # 2. Generate the 5-bullet technical summary
    llm = get_llm_factory()
    messages = [
        HumanMessage(
            content=(
                f"Instructions: {SYSTEM_PROMPT}\n\n"
                f"Title: {title}\nContent:\n{raw_content[:MAX_CONTENT_CHARS]}"
            )
        )
    ]

    logger.info("Generating TL;DR summary for: %.50s...", title)
    resp = await llm.ainvoke(messages)
    tldr_text = (resp.content or "").strip()

    if not tldr_text:
        raise ValueError(f"LLM returned an empty TL;DR summary for URL: {url}")

    # 3. Run CPU-bound embedding off the main asyncio event loop
    try:
        tldr_vector = await asyncio.to_thread(get_embedding, tldr_text)
    except Exception as exc:
        if "User location is not supported" in str(exc):
            logger.exception(
                "Google rejected source embedding because the request location is unsupported "
                "| operation=ingest_tldr_embedding category=%s model=%s "
                "hint=use a Google API supported in the deployment region or deploy from a supported region",
                category.value,
                settings.EMBEDDING_MODEL,
            )
        else:
            logger.exception(
                "Source embedding failed | operation=ingest_tldr_embedding category=%s model=%s",
                category.value,
                settings.EMBEDDING_MODEL,
            )
        raise
    # 4. Persist to PostgreSQL with race-condition handling
    seen_source = SeenSource(
        url_hash=url_hash,
        url=url,
        title=title,
        category=category,
        tldr_summary=tldr_text,
        embedding=tldr_vector,
    )

    try:
        db.add(seen_source)
        db.commit()
        db.refresh(seen_source)
        return seen_source
    except IntegrityError:
        db.rollback()
        logger.warning("Concurrent insert detected for url_hash=%s; returning existing row.", url_hash)
        existing = db.query(SeenSource).filter(SeenSource.url_hash == url_hash).first()
        if existing:
            return existing
        raise
    except Exception:
        db.rollback()
        logger.exception("Failed to persist SeenSource for url=%s", url)
        raise
