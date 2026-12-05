import logging
import os
import platform
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageStat

logger = logging.getLogger("Meme_Service")

STROKE_OFFSETS = (
    (-2, -2),
    (2, -2),
    (-2, 2),
    (2, 2),
    (-2, 0),
    (2, 0),
    (0, -2),
    (0, 2),
)

MIN_FONT_SIZE = 12
DEFAULT_FONT_SIZE = 40
LINE_SPACING = 5


def _get_font_candidates() -> list[Path]:
    """Build ordered bold font candidates for Linux (Docker), Windows, and macOS."""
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
        windir / "Fonts" / "impact.ttf",
        windir / "Fonts" / "arialbd.ttf",
        windir / "Fonts" / "calibrib.ttf",
        windir / "Fonts" / "seguisb.ttf",
    ]
    macos_fonts = [
        Path("/System/Library/Fonts/Supplemental/Impact.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        Path("/Library/Fonts/Arial Bold.ttf"),
    ]

    if system == "windows":
        ordered = windows_fonts + linux_fonts + macos_fonts
    elif system == "darwin":
        ordered = macos_fonts + linux_fonts + windows_fonts
    else:
        ordered = linux_fonts + windows_fonts + macos_fonts

    for font_dir in (Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), windir / "Fonts"):
        if font_dir.is_dir():
            ordered.extend(sorted(font_dir.rglob("*bold*.ttf"))[:5])
            ordered.extend(sorted(font_dir.rglob("*impact*.ttf"))[:3])

    seen: set[Path] = set()
    unique: list[Path] = []
    for candidate in ordered:
        if candidate not in seen:
            seen.add(candidate)
            unique.append(candidate)
    return unique


def _resolve_font_path() -> Path | None:
    """Return the first existing, readable bold font file for the current OS."""
    for candidate in _get_font_candidates():
        if candidate.is_file():
            return candidate
    return None


def _load_font(font_path: Path | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if font_path is not None:
        try:
            return ImageFont.truetype(str(font_path), size)
        except OSError:
            logger.warning("Failed to load font at %s; falling back to default font.", font_path)

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap_text(
    text: str,
    draw: ImageDraw.ImageDraw,
    font: ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    """Wrap text into lines that fit within max_width using rendered glyph metrics."""
    words = text.split()
    if not words:
        return []

    lines: list[str] = []
    current_line: list[str] = []

    for word in words:
        candidate = " ".join([*current_line, word])
        bbox = draw.textbbox((0, 0), candidate, font=font)
        line_width = bbox[2] - bbox[0]

        if line_width <= max_width or not current_line:
            current_line.append(word)
        else:
            lines.append(" ".join(current_line))
            current_line = [word]

    if current_line:
        lines.append(" ".join(current_line))

    return lines


def _fit_text_in_box(
    text: str,
    draw: ImageDraw.ImageDraw,
    font_path: Path | None,
    box_width: int,
    box_height: int,
) -> tuple[ImageFont.ImageFont, list[str], int]:
    """Shrink font size until wrapped lines fit within box_height or hit minimum size."""
    font_size = DEFAULT_FONT_SIZE
    font = _load_font(font_path, font_size)
    lines = _wrap_text(text, draw, font, box_width)
    line_step = font_size + LINE_SPACING
    total_height = len(lines) * line_step

    while font_size > MIN_FONT_SIZE and total_height > box_height:
        font_size = max(MIN_FONT_SIZE, font_size - 2)
        font = _load_font(font_path, font_size)
        lines = _wrap_text(text, draw, font, box_width)
        line_step = font_size + LINE_SPACING
        total_height = len(lines) * line_step

    return font, lines, total_height


def _draw_outlined_line(
    draw: ImageDraw.ImageDraw,
    line: str,
    x: int,
    y: int,
    font: ImageFont.ImageFont,
) -> None:
    for ox, oy in STROKE_OFFSETS:
        draw.text((x + ox, y + oy), line, font=font, fill="black")
    draw.text((x, y), line, font=font, fill="white")


def render_template_meme(
    template_path: str,
    output_path: str,
    box_coords: list[dict[str, Any]],
    texts: list[str],
) -> str:
    """Render wrapped, centered meme captions into bounding boxes and save as PNG."""
    template = Path(template_path)
    if not template.is_file():
        raise FileNotFoundError("Blank template not found at %s" % template_path)

    font_path = _resolve_font_path()
    if font_path is None:
        logger.warning(
            "No system bold font found on %s; using Pillow default font.",
            platform.system(),
        )

    with Image.open(template) as raw_img:
        img = raw_img.convert("RGB")
        if max(ImageStat.Stat(img).stddev) < 8:
            raise ValueError(f"Meme template has no usable image detail: {template_path}")
        draw = ImageDraw.Draw(img)

        for box, raw_text in zip(box_coords, texts):
            text = raw_text.upper().strip()
            if not text:
                continue

            bx = int(box["x"])
            by = int(box["y"])
            bw = int(box["w"])
            bh = int(box["h"])

            font, lines, total_h = _fit_text_in_box(text, draw, font_path, bw, bh)
            line_step = getattr(font, "size", DEFAULT_FONT_SIZE) + LINE_SPACING
            current_y = by + (bh - total_h) // 2

            for line in lines:
                line_bbox = draw.textbbox((0, 0), line, font=font)
                lw = line_bbox[2] - line_bbox[0]
                current_x = bx + (bw - lw) // 2
                _draw_outlined_line(draw, line, current_x, current_y, font)
                current_y += line_step

        out = Path(output_path)
        if out.parent:
            out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")

    logger.info("Saved rendered meme to %s", output_path)
    return str(out)