import logging
import os
import platform
import re
import unicodedata
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageStat

from services.meme_catalog import MEME_TEMPLATE_BY_ID, MEME_TEMPLATE_IDS

logger = logging.getLogger("Meme_Service")

STROKE_OFFSETS = ((-2, -2), (2, -2), (-2, 2), (2, 2), (-2, 0), (2, 0), (0, -2), (0, 2))
MIN_FONT_SIZE = 12
DEFAULT_FONT_SIZE = 40
LINE_SPACING = 5
BUILTIN_MEME_SIZE = (1080, 1080)
ACCENT_PALETTE = (
    (255, 116, 94), (255, 188, 66), (106, 168, 255), (255, 99, 132),
    (171, 130, 255), (67, 217, 189), (255, 159, 67), (119, 221, 119),
    (255, 92, 92), (242, 209, 107), (85, 209, 135), (104, 183, 255),
    (255, 107, 107), (189, 147, 249), (255, 209, 102), (244, 128, 36),
    (255, 200, 87), (240, 106, 155), (167, 139, 250), (84, 161, 255),
)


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
    windows_fonts = [windir / "Fonts" / name for name in ("impact.ttf", "arialbd.ttf", "calibrib.ttf", "seguisb.ttf")]
    mac_fonts = [Path("/System/Library/Fonts/Supplemental/Impact.ttf"), Path("/Library/Fonts/Arial Bold.ttf")]
    ordered = (windows_fonts + linux_fonts + mac_fonts) if system == "windows" else (linux_fonts + windows_fonts + mac_fonts)
    for directory in (Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), windir / "Fonts"):
        if directory.is_dir():
            ordered.extend(sorted(directory.rglob("*bold*.ttf"))[:5])
            ordered.extend(sorted(directory.rglob("*impact*.ttf"))[:3])
    return list(dict.fromkeys(ordered))


def _resolve_font_path() -> Path | None:
    for candidate in _get_font_candidates():
        if candidate.is_file():
            return candidate
    return None


def _load_font(font_path: Path | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if font_path is not None:
        try:
            return ImageFont.truetype(str(font_path), size)
        except OSError:
            logger.warning("Failed to load font at %s; using Pillow default.", font_path)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _sanitize_caption_text(text: str) -> str:
    """Remove unsupported glyphs and normalize whitespace for meme fonts."""
    replacements = str.maketrans({
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u00a0": " ",
    })
    normalized = unicodedata.normalize("NFKD", str(text or "").translate(replacements))
    cleaned = []
    for char in normalized:
        if char.isascii() and char.isprintable():
            cleaned.append(char)
        elif unicodedata.combining(char):
            continue
        else:
            cleaned.append(" ")
    return re.sub(r"\s+", " ", "".join(cleaned)).strip()


def _wrap_text(text: str, draw: ImageDraw.ImageDraw, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = " ".join([*current, word])
        if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width or not current:
            current.append(word)
        else:
            lines.append(" ".join(current))
            current = [word]
    if current:
        lines.append(" ".join(current))
    return lines


def _fit_text_in_box(
    text: str,
    draw: ImageDraw.ImageDraw,
    font_path: Path | None,
    box_width: int,
    box_height: int,
    preferred_size: int = DEFAULT_FONT_SIZE,
) -> tuple[ImageFont.ImageFont, list[str], int]:
    """Shrink wrapped text until it fits the available caption box."""
    size = preferred_size
    font = _load_font(font_path, size)
    lines = _wrap_text(text, draw, font, box_width)
    line_step = size + LINE_SPACING
    total_height = len(lines) * line_step
    while size > MIN_FONT_SIZE and total_height > box_height:
        size = max(MIN_FONT_SIZE, size - 2)
        font = _load_font(font_path, size)
        lines = _wrap_text(text, draw, font, box_width)
        line_step = size + LINE_SPACING
        total_height = len(lines) * line_step
    return font, lines, total_height


def _draw_outlined_line(
    draw: ImageDraw.ImageDraw,
    line: str,
    x: int,
    y: int,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int] = (255, 255, 255),
) -> None:
    for offset_x, offset_y in STROKE_OFFSETS:
        draw.text((x + offset_x, y + offset_y), line, font=font, fill=(8, 11, 19))
    draw.text((x, y), line, font=font, fill=fill)


def _draw_robot(draw: ImageDraw.ImageDraw, center_x: int, center_y: int, accent: tuple[int, int, int]) -> None:
    """Draw an original robot-and-laptop illustration for local meme layouts."""
    x, y = center_x, center_y
    draw.ellipse((x - 135, y - 145, x + 135, y + 125), fill=(38, 51, 78), outline=(91, 111, 151), width=5)
    draw.line((x, y - 175, x, y - 140), fill=(240, 245, 255), width=8)
    draw.ellipse((x - 14, y - 197, x + 14, y - 169), fill=accent)
    draw.rounded_rectangle((x - 85, y - 115, x + 85, y + 18), radius=36, fill=(242, 246, 255), outline=accent, width=6)
    draw.ellipse((x - 52, y - 70, x - 23, y - 41), fill=accent)
    draw.ellipse((x + 23, y - 70, x + 52, y - 41), fill=accent)
    draw.arc((x - 32, y - 23, x + 32, y + 5), start=10, end=170, fill=(17, 25, 43), width=6)
    draw.rounded_rectangle((x - 105, y + 53, x + 105, y + 145), radius=15, fill=(73, 91, 124))
    draw.rounded_rectangle((x - 145, y + 85, x + 145, y + 108), radius=9, fill=accent)
    draw.rounded_rectangle((x - 95, y + 157, x + 95, y + 173), radius=8, fill=(242, 246, 255))


def render_builtin_meme(output_path: str, template_id: str, top_text: str, bottom_text: str) -> str:
    """Render one of 20 distinct, asset-free meme layouts at social-media resolution."""
    if template_id not in MEME_TEMPLATE_BY_ID:
        raise ValueError(f"Unknown meme template: {template_id}")

    template_index = MEME_TEMPLATE_IDS.index(template_id)
    spec = MEME_TEMPLATE_BY_ID[template_id]
    layout = spec["layout"]
    accent = ACCENT_PALETTE[template_index % len(ACCENT_PALETTE)]
    width, height = BUILTIN_MEME_SIZE
    image = Image.new("RGB", BUILTIN_MEME_SIZE, (13, 19, 34))
    draw = ImageDraw.Draw(image)
    font_path = _resolve_font_path()
    if font_path is None:
        logger.warning("No system bold font found; using Pillow default for meme template %s.", template_id)

    for y in range(height):
        blend = y / (height - 1)
        draw.line((0, y, width, y), fill=(int(12 + 12 * blend), int(19 + 14 * blend), int(34 + 22 * blend)))
    draw.rounded_rectangle((30, 30, 1050, 1050), radius=45, outline=(56, 72, 103), width=3)
    draw.rounded_rectangle((66, 66, 1014, 1014), radius=34, fill=(23, 32, 52), outline=(45, 61, 90), width=2)

    def text_box(text: str, box: tuple[int, int, int, int], size: int = 50, color=(255, 255, 255)) -> None:
        left, top, right, bottom = box
        normalized = _sanitize_caption_text(text).upper()
        font, lines, used_height = _fit_text_in_box(normalized, draw, font_path, right - left, bottom - top, size)
        step = getattr(font, "size", size) + LINE_SPACING
        y = top + max(0, (bottom - top - used_height) // 2)
        for line in lines:
            line_width = draw.textbbox((0, 0), line, font=font)[2]
            _draw_outlined_line(draw, line, left + (right - left - line_width) // 2, y, font, fill=tuple(color))
            y += step

    label_font = _load_font(font_path, 24)
    draw.rounded_rectangle((100, 88, 490, 142), radius=18, fill=accent)
    draw.text((122, 102), f"MEME LAB  /  {template_id.replace('_', ' ').upper()[:23]}", font=label_font, fill=(13, 19, 34))

    if layout in {"choice", "distraction"}:
        text_box(top_text, (145, 180, 935, 340), 52)
        _draw_robot(draw, 390 if layout == "distraction" else 405, 600, accent)
        if layout == "distraction":
            draw.ellipse((690, 475, 900, 685), fill=accent, outline=(255, 255, 255), width=5)
            text_box(spec["top_label"], (625, 690, 940, 760), 26)
        else:
            draw.rounded_rectangle((650, 440, 900, 720), radius=30, fill=(36, 48, 72), outline=accent, width=5)
            draw.ellipse((730, 505, 820, 595), fill=(120, 139, 170))
            draw.arc((700, 580, 850, 700), start=180, end=360, fill=accent, width=18)
            text_box(spec["top_label"], (660, 735, 890, 800), 25)
        text_box(bottom_text, (145, 840, 935, 990), 48)
    elif layout in {"spectrum", "levels"}:
        level_labels = ("JUST USE THE API", "ADD A WRAPPER", "BUILD AN AGENT", "ADD A MULTI-AGENT PLATFORM")
        active_levels = 3 if layout == "spectrum" else 4
        for index in range(active_levels):
            inset = 155 + index * 60
            y0 = 355 + index * 130
            draw.rounded_rectangle((inset, y0, width - inset, y0 + 100), radius=24, fill=(36 + index * 7, 48 + index * 6, 72 + index * 5), outline=accent, width=4)
            draw.ellipse((inset + 24, y0 + 24, inset + 76, y0 + 76), fill=accent)
            text_box(level_labels[index], (inset + 95, y0 + 16, width - inset - 20, y0 + 82), 27)
        text_box(top_text, (140, 175, 940, 320), 50)
        text_box(bottom_text, (140, 870, 940, 995), 48)
    elif layout == "buttons":
        text_box(top_text, (140, 175, 940, 320), 50)
        for x0, label, y0 in ((145, spec["top_label"], 390), (555, spec["bottom_label"], 600)):
            draw.rounded_rectangle((x0, y0, x0 + 380, y0 + 190), radius=30, fill=(35, 47, 70), outline=accent, width=6)
            draw.ellipse((x0 + 20, y0 + 20, x0 + 54, y0 + 54), fill=accent)
            text_box(label, (x0 + 35, y0 + 62, x0 + 345, y0 + 135), 30)
        text_box(bottom_text, (145, 845, 935, 990), 48)
    elif layout == "plan":
        text_box(top_text, (140, 165, 940, 290), 48)
        for index in range(3):
            y0 = 330 + index * 145
            draw.rounded_rectangle((170, y0, 910, y0 + 108), radius=18, fill=(35, 47, 70), outline=accent if index == 2 else (67, 82, 111), width=4)
            draw.ellipse((195, y0 + 34, 235, y0 + 74), fill=accent if index == 2 else (125, 140, 165))
            text_box((top_text, "ADD THE AGENT", "REALITY CHECK")[index], (255, y0 + 15, 870, y0 + 92), 30)
        text_box(bottom_text, (140, 865, 940, 990), 46)
    elif layout == "sign":
        text_box(top_text, (140, 180, 940, 320), 50)
        draw.line((540, 390, 540, 450), fill=(170, 180, 198), width=18)
        draw.rounded_rectangle((215, 445, 865, 745), radius=24, fill=(217, 223, 232), outline=accent, width=12)
        text_box(bottom_text, (270, 500, 810, 685), 46, color=(15, 20, 30))
        draw.line((540, 745, 540, 835), fill=(170, 180, 198), width=20)
    elif layout in {"point", "nope", "success", "trade", "reverse", "duck", "stamp"}:
        text_box(top_text, (145, 180, 935, 330), 50)
        _draw_robot(draw, 540, 600, accent)
        if layout == "nope":
            draw.line((285, 430, 795, 795), fill=accent, width=35)
            draw.line((795, 430, 285, 795), fill=accent, width=35)
        elif layout == "stamp":
            draw.rounded_rectangle((180, 455, 900, 710), radius=18, outline=accent, width=14)
        elif layout == "trade":
            draw.rounded_rectangle((160, 420, 920, 500), radius=22, fill=(36, 48, 72), outline=accent, width=4)
        elif layout == "duck":
            draw.ellipse((745, 500, 895, 650), fill=(255, 212, 85), outline=(255, 245, 185), width=8)
            draw.polygon(((870, 550), (955, 580), (870, 600)), fill=(255, 145, 60))
        text_box(bottom_text, (140, 850, 940, 990), 46)
    else:
        text_box(top_text, (140, 175, 940, 315), 48)
        draw.rounded_rectangle((145, 365, 935, 785), radius=28, fill=(31, 42, 65), outline=accent, width=5)
        if layout == "fire":
            for x, y, radius, color in ((330, 650, 100, (255, 88, 64)), (520, 590, 140, (255, 147, 51)), (710, 660, 90, (255, 210, 74))):
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
            _draw_robot(draw, 540, 590, accent)
        elif layout == "warning":
            draw.polygon(((540, 415), (820, 715), (260, 715)), fill=(255, 190, 55), outline=accent)
            text_box("!", (440, 485, 640, 665), 120, color=(20, 24, 31))
        elif layout == "terminal":
            draw.rounded_rectangle((190, 415, 890, 735), radius=18, fill=(11, 17, 28), outline=(83, 104, 139), width=4)
            text_box(">_", (225, 450, 360, 545), 44, color=accent)
            text_box(spec["top_label"], (350, 455, 850, 540), 27)
        elif layout == "calendar":
            draw.rounded_rectangle((350, 420, 730, 735), radius=22, fill=(238, 242, 250), outline=accent, width=8)
            draw.rounded_rectangle((350, 420, 730, 510), radius=22, fill=accent)
            text_box("FRIDAY", (380, 535, 700, 690), 52, color=(25, 31, 44))
        elif layout == "merge":
            draw.line((280, 460, 800, 695), fill=(95, 170, 255), width=18)
            draw.line((800, 460, 280, 695), fill=(255, 118, 137), width=18)
            draw.ellipse((485, 555, 595, 665), fill=accent)
        elif layout == "split":
            draw.line((540, 415, 540, 735), fill=(84, 99, 128), width=4)
            text_box(spec["top_label"], (180, 490, 510, 660), 34)
            text_box(spec["bottom_label"], (570, 490, 900, 660), 34)
        text_box(bottom_text, (140, 845, 940, 985), 46)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out, format="PNG", optimize=True)
    logger.info("Rendered built-in meme | template_id=%s output=%s", template_id, out)
    return str(out)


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
        logger.warning("No system bold font found on %s; using Pillow default font.", platform.system())

    with Image.open(template) as raw_img:
        img = raw_img.convert("RGB")
        if max(ImageStat.Stat(img).stddev) < 8:
            raise ValueError(f"Meme template has no usable image detail: {template_path}")
        draw = ImageDraw.Draw(img)
        for box, raw_text in zip(box_coords, texts):
            text = _sanitize_caption_text(raw_text).upper()
            if not text:
                continue
            bx, by = int(box["x"]), int(box["y"])
            bw, bh = int(box["w"]), int(box["h"])
            font, lines, total_h = _fit_text_in_box(text, draw, font_path, bw, bh)
            line_step = getattr(font, "size", DEFAULT_FONT_SIZE) + LINE_SPACING
            current_y = by + (bh - total_h) // 2
            for line in lines:
                line_width = draw.textbbox((0, 0), line, font=font)[2]
                current_x = bx + (bw - line_width) // 2
                _draw_outlined_line(draw, line, current_x, current_y, font)
                current_y += line_step

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")

    logger.info("Saved rendered meme to %s", output_path)
    return str(out)
