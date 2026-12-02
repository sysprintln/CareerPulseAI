import logging

import asyncio
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from db.models import ContentCategory, SessionLocal
from db.seed_viral_posts import seed_style_database
from db.vector_store import get_style_examples
from services.deduplication import is_semantically_duplicate
from services.post_processor import post_process_linkedin_text
from services.tldr_service import generate_tldr_and_check_db

logger = logging.getLogger("Verify_RAG_Pipeline")

SAMPLE_URL = "https://techcrunch.com/llama-release-2026"
SAMPLE_TITLE = "Meta Releases Llama 3.3 70B Weights"
SAMPLE_ARTICLE = (
    "Llama 3.3 70B is a massive breakthrough. It matches the performance of the giant 405B model "
    "while being run on standard hardware setups. This makes private local models a real choice."
)
SAMPLE_DRAFT = (
    "🚀 Llama 3.3 has landed! In today's fast-paced world, this changes everything. 🌐\n\n\n\n"
    "This model will revolutionize custom pipelines seamlessly! ⚡\n\n"
    "Let's delve into why this is a testament to open weights. 🔥"
)


async def verify_rag_pipeline() -> None:
    """Runs an end-to-end verification of the RAG, deduplication, and post-processing pipeline."""
    logger.info("Verifying RAG and post-processing pipeline...")

    # 1. Seed style store (also initializes DB tables)
    seed_style_database()

    with SessionLocal() as db:
        # 2. Generate TL;DR and persist embedding
        seen_source = await generate_tldr_and_check_db(
            db=db,
            url=SAMPLE_URL,
            title=SAMPLE_TITLE,
            raw_content=SAMPLE_ARTICLE,
            category=ContentCategory.AI_NEWS,
        )
        assert seen_source.tldr_summary, "Expected a non-empty TL;DR summary."
        logger.info("TL;DR summary:\n%s", seen_source.tldr_summary)

        # 3. Verify semantic deduplication against the stored summary
        duplicate_detected = is_semantically_duplicate(
            db,
            seen_source.tldr_summary,
        )
        assert duplicate_detected, "Expected semantic duplicate check to match the stored summary."
        logger.info("Semantic deduplication check: duplicate_detected=%s", duplicate_detected)

        # 4. Fetch few-shot style examples via pgvector
        style_matches = get_style_examples(
            db,
            ContentCategory.AI_NEWS,
            seen_source.tldr_summary,
        )
        assert len(style_matches) > 0, "Expected at least one matching style template."
        logger.info("Retrieved %d matching style template(s).", len(style_matches))

        # 5. Verify LinkedIn draft post-processor
        clean_draft = post_process_linkedin_text(SAMPLE_DRAFT)
        assert "\n\n\n" not in clean_draft, "Triple newlines were not collapsed."
        logger.info("Post-processed draft:\n---\n%s\n---", clean_draft)

    logger.info("RAG and post-processing pipeline verified successfully.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
    asyncio.run(verify_rag_pipeline())