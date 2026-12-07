import logging
import uuid
from pathlib import Path

from db.models import MemeTemplate, SessionLocal
from services.meme_catalog import MEME_TEMPLATE_IDS
from services.meme_service import render_builtin_meme, render_template_meme

logger = logging.getLogger("Meme_Service")

GENERATED_MEMES_DIR = Path("assets/memes/generated")
WEB_MEMES_BASE_URL = "/static/memes/generated"


def revise_meme_captions(
    template_id: str,
    new_top_text: str,
    new_bottom_text: str,
) -> dict[str, str]:
    """Re-render a cached built-in or database meme with updated captions."""
    with SessionLocal() as db:
        template = db.query(MemeTemplate).filter_by(id=template_id).first()

    GENERATED_MEMES_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"rev_{uuid.uuid4().hex[:10]}.png"
    output_path = GENERATED_MEMES_DIR / filename

    if template is None:
        if template_id not in MEME_TEMPLATE_IDS:
            raise FileNotFoundError("Meme template %s is not registered." % template_id)
        saved_path = render_builtin_meme(
            output_path=str(output_path),
            template_id=template_id,
            top_text=new_top_text,
            bottom_text=new_bottom_text,
        )
    else:
        saved_path = render_template_meme(
            template_path=str(template.file_path),
            output_path=str(output_path),
            box_coords=template.box_coordinates_json,
            texts=[new_top_text, new_bottom_text],
        )

    final_name = Path(saved_path).name
    logger.info("Re-rendered meme template %s to %s", template_id, saved_path)
    return {
        "local_path": saved_path,
        "web_url": f"{WEB_MEMES_BASE_URL}/{final_name}",
    }
