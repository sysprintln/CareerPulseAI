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
    output_path: str | None = None,
) -> dict[str, str]:
    """Re-render a cached built-in or database meme with updated captions."""
    with SessionLocal() as db:
        template = db.query(MemeTemplate).filter_by(id=template_id).first()

    GENERATED_MEMES_DIR.mkdir(parents=True, exist_ok=True)
    if output_path is None:
        output_path = str(GENERATED_MEMES_DIR / f"rev_{uuid.uuid4().hex[:10]}.png")
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    if template is None or not Path(template.file_path).is_file():
        if template_id not in MEME_TEMPLATE_IDS:
            raise FileNotFoundError("Meme template %s is not registered." % template_id)
        saved_path = render_builtin_meme(
            output_path=str(output_path),
            template_id=template_id,
            top_text=new_top_text,
            bottom_text=new_bottom_text,
        )
    else:
        try:
            saved_path = render_template_meme(
                template_path=str(template.file_path),
                output_path=str(output_file),
                box_coords=template.box_coordinates_json,
                texts=[new_top_text, new_bottom_text],
            )
        except Exception:
            if template_id not in MEME_TEMPLATE_IDS:
                raise
            logger.exception("Saved meme template failed; using built-in layout | template_id=%s", template_id)
            saved_path = render_builtin_meme(
                output_path=str(output_file),
                template_id=template_id,
                top_text=new_top_text,
                bottom_text=new_bottom_text,
            )

    final_name = Path(saved_path).name
    logger.info("Re-rendered meme template %s to %s", template_id, saved_path)
    return {
        "local_path": saved_path,
        "web_url": f"{WEB_MEMES_BASE_URL}/{final_name}",
    }
