import logging
import os
from pathlib import Path
from typing import Optional

import httpx

logger = logging.getLogger("Meme_Service")

IMGFLIP_CAPTION_URL = "https://api.imgflip.com/caption_image"


def _get_imgflip_credentials() -> tuple[Optional[str], Optional[str]]:
    username = os.getenv("IMGFLIP_USERNAME", "").strip()
    password = os.getenv("IMGFLIP_PASSWORD", "").strip()
    if not username or not password:
        return None, None
    return username, password


async def _download_image(
    client: httpx.AsyncClient,
    image_url: str,
    output_path: str,
) -> str:
    img_resp = await client.get(image_url)
    img_resp.raise_for_status()

    out = Path(output_path)
    if out.parent:
        out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(img_resp.content)
    return str(out)


async def generate_imgflip_meme(
    template_id: str,
    top_text: str,
    bottom_text: str,
    output_path: str,
) -> Optional[str]:
    """Caption an Imgflip template and save the rendered image locally."""
    username, password = _get_imgflip_credentials()
    if not username or not password:
        logger.debug("Imgflip credentials not configured; skipping Imgflip generation.")
        return None

    payload = {
        "template_id": template_id,
        "username": username,
        "password": password,
        "text0": top_text,
        "text1": bottom_text,
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            resp = await client.post(IMGFLIP_CAPTION_URL, data=payload)
            resp.raise_for_status()

            body = resp.json()
            if not isinstance(body, dict) or not body.get("success"):
                error_msg = body.get("error_message") if isinstance(body, dict) else "unexpected payload"
                logger.warning("Imgflip captioning unsuccessful: %s", error_msg)
                return None

            data = body.get("data") or {}
            image_url = data.get("url")
            if not image_url:
                logger.warning("Imgflip response missing image URL.")
                return None

            saved_path = await _download_image(client, image_url, output_path)
            logger.info("Saved Imgflip meme to %s", saved_path)
            return saved_path
        except (httpx.HTTPError, ValueError, OSError) as exc:
            logger.exception("Imgflip meme generation failed: %s", exc, exc_info=True)
            return None