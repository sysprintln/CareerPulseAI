import re

MAX_EMOJIS = 3

AI_BUZZWORDS = (
    r"\bin today's fast-paced world\b",
    r"\bin conclusion\b",
    r"\bit's worth noting(?: that)?\b",
    r"\bdelve into\b",
    r"\btestament to\b",
    r"\bbeacons of\b",
    r"\bmoreover\b",
    r"\bfurthermore\b",
    r"\brevolutionize\b",
    r"\bseamlessly\b",
)

BUZZWORD_PATTERN = re.compile(
    rf"(?:{'|'.join(AI_BUZZWORDS)})[,:\s]*",
    flags=re.IGNORECASE,
)

# Covers supplementary-plane emojis as well as common BMP symbols/dingbats (e.g., ✨, ✅, ⚡, ⚠️)
EMOJI_PATTERN = re.compile(
    r"[\U00010000-\U0010FFFF\u2600-\u27BF]\uFE0F?",
    flags=re.UNICODE,
)


def _limit_emojis(text: str, max_count: int = MAX_EMOJIS) -> str:
    """Keeps up to `max_count` emojis in order of appearance and strips the rest."""
    count = 0

    def _replace(match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return match.group(0) if count <= max_count else ""

    return EMOJI_PATTERN.sub(_replace, text)


def post_process_linkedin_text(text: str, max_emojis: int = MAX_EMOJIS) -> str:
    """
    Cleans generated LinkedIn drafts so they read naturally:
    1. Strips robotic AI transitional phrases and dangling punctuation/spaces.
    2. Caps emojis at `max_emojis` per post.
    3. Normalizes line breaks and collapses triple-newline bloat into single blank lines.
    """
    if not text or not text.strip():
        return ""

    # 1. Remove robotic buzzwords along with trailing comma/space artifacts
    processed = BUZZWORD_PATTERN.sub("", text.replace("**", ""))

    # 2. Cap total emoji count
    processed = _limit_emojis(processed, max_count=max_emojis)

    # 3. Clean up double spaces or orphan leading spaces caused by removals
    processed = re.sub(r"[ \t]{2,}", " ", processed)
    processed = re.sub(r"^[ \t]+", "", processed, flags=re.MULTILINE)

    # 4. Normalize CRLF and collapse 3+ consecutive newlines into a single blank line (\n\n)
    processed = processed.replace("\r\n", "\n")
    processed = re.sub(r"\n{3,}", "\n\n", processed)

    return processed.strip()