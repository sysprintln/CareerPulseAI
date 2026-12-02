import logging
import uuid
from pathlib import Path

from db.models import MemeTemplate, SessionLocal
from services.meme_service import render_template_meme

logger = logging.getLogger("Meme_Service")

GENERATED_MEMES_DIR = Path("assets/memes/generated")
WEB_MEMES_BASE_URL = "/static/memes/generated"


def revise_meme_captions(
    template_id: str,
    new_top_text: str,
    new_bottom_text: str,
) -> dict[str, str]:
    """Re-render a cached local meme template with updated top and bottom captions."""
    with SessionLocal() as db:
        template = db.query(MemeTemplate).filter_by(id=template_id).first()
        if template is None:
            raise FileNotFoundError("Meme template %s is not registered." % template_id)

        template_path = str(template.file_path)
        box_coords = template.box_coordinates_json

    GENERATED_MEMES_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"rev_{uuid.uuid4().hex[:10]}.png"
    output_path = GENERATED_MEMES_DIR / filename

    saved_path = render_template_meme(
        template_path=template_path,
        output_path=str(output_path),
        box_coords=box_coords,
        texts=[new_top_text, new_bottom_text],
    )
    final_name = Path(saved_path).name

    logger.info("Re-rendered meme template %s to %s", template_id, saved_path)
    return {
        "local_path": saved_path,
        "web_url": f"{WEB_MEMES_BASE_URL}/{final_name}",
    }