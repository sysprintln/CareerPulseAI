import asyncio
import logging
import os
import platform
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image, ImageDraw, ImageFont

from services.meme_service import _wrap_text

logger = logging.getLogger("Meme_Service")

POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt"
HEADER_RATIO = 0.22
FONT_SIZE_RATIO = 0.28
TEXT_WIDTH_RATIO = 0.90
LINE_SPACING = 6
MAX_RETRIES = 3
RETRY_BASE_DELAY = 3.0
RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


def _get_font_candidates() -> list[Path]:
    """Build ordered font candidates for Linux (Docker) and Windows."""
    system = platform.system().lower()
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))

    linux_fonts = [
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/local/share/fonts/DejaVuSans-Bold.ttf"),
        Path.home() / ".local/share/fonts/DejaVuSans-Bold.ttf",
    ]
    windows_fonts = [
        windir / "Fonts" / "arialbd.ttf",
        windir / "Fonts" / "impact.ttf",
        windir / "Fonts" / "calibrib.ttf",
        windir / "Fonts" / "seguisb.ttf",
    ]

    ordered = (windows_fonts + linux_fonts) if system == "windows" else (linux_fonts + windows_fonts)

    for font_dir in (Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), windir / "Fonts"):
        if font_dir.is_dir():
            ordered.extend(sorted(font_dir.rglob("*bold*.ttf"))[:5])

    seen: set[Path] = set()
    unique: list[Path] = []
    for candidate in ordered:
        if candidate not in seen:
            seen.add(candidate)
            unique.append(candidate)
    return unique


def _load_header_font(font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load the first available bold font for the current OS, or fall back to Pillow default."""
    for font_path in _get_font_candidates():
        if font_path.is_file():
            try:
                return ImageFont.truetype(str(font_path), font_size)
            except OSError:
                logger.debug("Skipping unreadable font candidate: %s", font_path)

    logger.warning(
        "No bold TrueType font found on %s; falling back to Pillow default font.",
        platform.system(),
    )
    try:
        return ImageFont.load_default(size=font_size)
    except TypeError:
        return ImageFont.load_default()


async def _fetch_raw_image(prompt: str, raw_image_path: Path) -> None:
    encoded_prompt = quote(prompt)
    url = f"{POLLINATIONS_BASE_URL}/{encoded_prompt}?width=1080&height=1080&nologo=true"

    async with httpx.AsyncClient(timeout=60.0) as client:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = await client.get(url)
                if resp.status_code in RETRYABLE_STATUS_CODES and attempt < MAX_RETRIES:
                    delay = RETRY_BASE_DELAY * attempt
                    logger.warning(
                        "Pollinations returned %s on attempt %d/%d; retrying in %.1fs...",
                        resp.status_code,
                        attempt,
                        MAX_RETRIES,
                        delay,
                    )
                    await asyncio.sleep(delay)
                    continue

                resp.raise_for_status()
                raw_image_path.write_bytes(resp.content)
                return
            except httpx.TransportError as exc:
                if attempt < MAX_RETRIES:
                    delay = RETRY_BASE_DELAY * attempt
                    logger.warning(
                        "Pollinations transport error (%s) on attempt %d/%d; retrying in %.1fs...",
                        exc,
                        attempt,
                        MAX_RETRIES,
                        delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise


def _compose_header_meme(
    raw_image_path: Path,
    output_path: Path,
    header_text: str,
) -> None:
    with Image.open(raw_image_path) as raw_img:
        base_img = raw_img.convert("RGB")

    bw, bh = base_img.size
    header_height = int(bh * HEADER_RATIO)
    composed = Image.new("RGB", (bw, bh + header_height), "white")
    composed.paste(base_img, (0, header_height))

    draw = ImageDraw.Draw(composed)
    font_size = max(12, int(header_height * FONT_SIZE_RATIO))
    font = _load_header_font(font_size)
    line_step = getattr(font, "size", font_size) + LINE_SPACING

    lines = _wrap_text(header_text.upper(), draw, font, int(bw * TEXT_WIDTH_RATIO))
    current_y = (header_height - (len(lines) * line_step)) // 2

    for line in lines:
        line_bbox = draw.textbbox((0, 0), line, font=font)
        lw = line_bbox[2] - line_bbox[0]
        current_x = (bw - lw) // 2
        draw.text((current_x, current_y), line, font=font, fill="black")
        current_y += line_step

    composed.save(output_path, format="PNG")


async def generate_pollinations_meme(
    prompt: str,
    header_text: str,
    output_path: str,
) -> str:
    """Fetch an AI image from Pollinations and add a top white header caption bar."""
    out = Path(output_path)
    if out.parent:
        out.parent.mkdir(parents=True, exist_ok=True)

    raw_image_path = out.with_name(f"{out.name}.raw.png")

    try:
        await _fetch_raw_image(prompt, raw_image_path)
        _compose_header_meme(raw_image_path, out, header_text)
    finally:
        if raw_image_path.exists():
            raw_image_path.unlink()

    logger.info("Saved Pollinations meme to %s", output_path)
    return str(out)