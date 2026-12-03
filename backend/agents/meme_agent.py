import json
import logging
import re
from typing import Any, Dict, Literal, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from agents.llm_wrapper import get_llm_factory

logger = logging.getLogger("Meme_Agent")

ALLOWED_TEMPLATES = (
    "drake_hotline",
    "distracted_boyfriend",
    "midwit",
    "two_buttons",
    "grus_plan",
)

SYSTEM_PROMPT = """You are a social media manager and tech meme creator.
Read the topic summary and produce a viral, humorous tech meme concept.
Return ONLY a single valid JSON object with no surrounding prose or markdown fences.

Use this schema:
{
  "mode": "template",
  "template_id": "drake_hotline",
  "top_text": "Top setup or caption",
  "bottom_text": "Bottom punchline",
  "ai_image_prompt": null,
  "linkedin_caption": "Short, engaging LinkedIn post for the meme."
}

Rules:
- "mode" must be "template" or "ai_custom".
- When "mode" is "template", set "template_id" to one of: drake_hotline, distracted_boyfriend, midwit, two_buttons, grus_plan, and set "ai_image_prompt" to null.
- When "mode" is "ai_custom", set "ai_image_prompt" to a detailed visual description with no text inside the image, and set "template_id" to null.
"""


class MemeConcept(BaseModel):
    mode: Literal["template", "ai_custom"] = "template"
    template_id: Optional[Literal[
        "drake_hotline",
        "distracted_boyfriend",
        "midwit",
        "two_buttons",
        "grus_plan",
    ]] = "drake_hotline"
    top_text: str = Field(..., min_length=1)
    bottom_text: str = Field(..., min_length=1)
    ai_image_prompt: Optional[str] = None
    linkedin_caption: str = Field(..., min_length=1)


def _extract_json_payload(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        parts = text.split("```")
        if len(parts) >= 3:
            content = parts[1]
            return content[4:].strip() if content.lower().startswith("json") else content.strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


def _fallback_meme_concept(topic_tldr: str) -> MemeConcept:
    """Return a usable local concept when both model providers are unavailable."""
    compact_tldr = re.sub(r"\s+", " ", topic_tldr).strip()
    if len(compact_tldr) > 120:
        compact_tldr = f"{compact_tldr[:117].rstrip()}..."
    return MemeConcept(
        top_text="WHEN THE AI DEMO LOOKS PERFECT",
        bottom_text=f"BUT PROD STILL SAYS: {compact_tldr}",
        linkedin_caption="AI systems are impressive right up until production adds real-world constraints.",
    )


def _parse_meme_concept(raw_content: Any) -> MemeConcept:
    if not isinstance(raw_content, str):
        raise ValueError(f"Expected text response, got {type(raw_content).__name__}.")
    return MemeConcept.model_validate(json.loads(_extract_json_payload(raw_content)))


async def generate_meme_concept(topic_tldr: str, category: str) -> Dict[str, Any]:
    """Generate a meme concept while tolerating provider format/API failures."""
    if not topic_tldr.strip():
        raise ValueError("topic_tldr must not be empty.")

    # Do not request provider-native JSON/tool schemas: the configured Groq
    # reasoning model does not support them. Parse the explicitly requested
    # JSON ourselves and keep a local fallback for provider outages.
    llm = get_llm_factory(temperature=0)
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=f"Category: {category.strip()}\nTopic TL;DR:\n{topic_tldr.strip()}"),
    ]

    logger.info("Generating meme concept for category=%s", category)
    for attempt in range(2):
        try:
            response = await llm.ainvoke(messages)
            return _parse_meme_concept(response.content).model_dump()
        except Exception as exc:
            if attempt == 0:
                logger.warning("Invalid meme response; retrying with strict JSON instructions: %s", exc)
                messages.append(HumanMessage(content=(
                    "Your previous response was invalid. Return only one JSON object "
                    "matching the schema exactly; do not return a number, prose, or markdown."
                )))
                continue
            logger.exception("Meme concept generation failed after retry: %s", exc)
            logger.warning("Using local meme concept fallback.")
            return _fallback_meme_concept(topic_tldr).model_dump()
