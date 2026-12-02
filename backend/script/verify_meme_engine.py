import asyncio
import logging
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from PIL import Image

from agents.meme_agent import generate_meme_concept
from db.models import MemeTemplate, SessionLocal
from services.meme_service import render_template_meme
from services.pollinations_service import generate_pollinations_meme

logger = logging.getLogger("Meme_Verification")

TEMPLATES_DIR = BACKEND_DIR / "assets/memes/templates"
GENERATED_DIR = BACKEND_DIR / "assets/memes/generated"
MOCK_TEMPLATE_PATH = TEMPLATES_DIR / "drake.jpg"
RENDERED_MEME_PATH = GENERATED_DIR / "test_drake_rendered.png"
CUSTOM_VISUAL_PATH = GENERATED_DIR / "test_flux_visual.png"

SAMPLE_TOPIC_TLDR = (
    "Llama 3.3 70b open-weights model matches the 405b model benchmark at 1/10th latency."
)
SAMPLE_VISUAL_PROMPT = "A cute programmer robot holding an open-weights heavy box"


def _ensure_mock_template(template_path: Path) -> None:
    """Create a placeholder template image locally if one is not already present."""
    template_path.parent.mkdir(parents=True, exist_ok=True)
    if not template_path.exists():
        Image.new("RGB", (800, 800), "grey").save(template_path, format="JPEG")
        logger.info("Created temporary blank template at %s", template_path)


def _load_template_config(template_id: str) -> tuple[str, object] | None:
    """Fetch template path and bounding boxes before closing the DB session."""
    with SessionLocal() as db:
        template = db.query(MemeTemplate).filter_by(id=template_id).first()
        if template is None:
            return None
        return str(template.file_path), template.box_coordinates_json


async def verify_meme_engine() -> None:
    """Run end-to-end checks for meme concept generation, local rendering, and AI visuals."""
    logger.info("Running meme engine verification...")

    concept = await generate_meme_concept(
        topic_tldr=SAMPLE_TOPIC_TLDR,
        category="ai_news",
    )
    logger.info("LLM meme concept generated:")
    logger.info("  Template choice: %s", concept.get("template_id"))
    logger.info("  Top text: %s", concept.get("top_text"))
    logger.info("  Bottom text: %s", concept.get("bottom_text"))
    logger.info("  Custom visual prompt: %s", concept.get("ai_image_prompt"))

    template_config = _load_template_config("drake_hotline")
    if template_config is not None:
        _, box_coords = template_config
        _ensure_mock_template(MOCK_TEMPLATE_PATH)

        rendered_path = render_template_meme(
            template_path=str(MOCK_TEMPLATE_PATH),
            output_path=str(RENDERED_MEME_PATH),
            box_coords=box_coords,
            texts=[concept["top_text"], concept["bottom_text"]],
        )
        logger.info("Rendered template meme locally to %s", rendered_path)
    else:
        logger.warning("Template 'drake_hotline' not found in database; skipping local template render.")

    logger.info("Fetching custom AI image from Pollinations.ai...")
    await generate_pollinations_meme(
        prompt=SAMPLE_VISUAL_PROMPT,
        header_text=concept["top_text"],
        output_path=str(CUSTOM_VISUAL_PATH),
    )
    logger.info("Saved Pollinations meme with header bar to %s", CUSTOM_VISUAL_PATH)
    logger.info("Meme engine verification complete.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    asyncio.run(verify_meme_engine())