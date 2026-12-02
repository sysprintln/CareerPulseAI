import logging
from typing import TypedDict

from sqlalchemy import select

from db.models import ContentCategory, SessionLocal, ViralStyleExample, init_db
from db.vector_store import get_embedding

logger = logging.getLogger("Seed_Style_DB")


class SeedPost(TypedDict):
    category: ContentCategory
    hook_style: str
    post_text: str


SEED_VIRAL_POSTS: list[SeedPost] = [
    {
        "category": ContentCategory.AI_NEWS,
        "hook_style": "direct_impact",
        "post_text": (
            "Llama 3.3 70B just dropped, and it matches Llama 3.1 405B performance at 10x lower latency.\n\n"
            "Here is the breakdown of the open weights milestone:\n\n"
            "• Massive Context: Full 128K context window natively supported.\n"
            "• Agent ready: Excellent tool use and function call accuracy.\n"
            "• Cost efficiency: It fits on cheaper GPU setups with high generation speeds.\n\n"
            "The barrier to custom enterprise AI workflows is officially zero."
        ),
    },
    {
        "category": ContentCategory.AI_SCAM,
        "hook_style": "alert_urgency",
        "post_text": (
            "URGENT: Deepfake voice scams are now targeting executive teams.\n\n"
            "Scammers clone an employee's voice using a 5-second sample from an online webinar, "
            "then call the finance desk requesting wire transfers.\n\n"
            "Protect your company today:\n"
            "1. Establish a verbal 'safeword' for critical financial approvals.\n"
            "2. Always verify requests via a secondary communication channel.\n"
            "3. Educate your customer-facing teams about deepfake indicators."
        ),
    },
]


def seed_style_database() -> None:
    """Initializes database tables and idempotently seeds `viral_style_examples`."""
    logger.info("Seeding RAG few-shot style store...")
    init_db()

    with SessionLocal() as db:
        try:
            existing_texts = set(
                db.scalars(select(ViralStyleExample.post_text)).all()
            )

            new_examples = [
                ViralStyleExample(
                    category=data["category"],
                    hook_style=data["hook_style"],
                    post_text=data["post_text"],
                    embedding=get_embedding(data["post_text"]),
                )
                for data in SEED_VIRAL_POSTS
                if data["post_text"] not in existing_texts
            ]

            if not new_examples:
                logger.info("RAG few-shot style store is already up to date.")
                return

            db.add_all(new_examples)
            db.commit()
            logger.info("Seeded %d new viral style example(s).", len(new_examples))

        except Exception:
            db.rollback()
            logger.exception("Failed to seed viral style database.")
            raise


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
    seed_style_database()