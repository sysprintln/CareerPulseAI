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

            if content.lower().startswith("json"):
                content = content[4:]

            return content.strip()

    start = text.find("{")
    end = text.rfind("}")

    if start != -1 and end != -1 and end > start:
        return text[start:end + 1]

    return text


async def generate_meme_concept(topic_tldr: str, category: str) -> Dict[str, Any]:
    """Generate a structured tech meme concept from a TL;DR summary and category."""
    if not topic_tldr.strip():
        raise ValueError("topic_tldr must not be empty.")

    llm = get_llm_factory()
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=f"Category: {category.strip()}\nTopic TL;DR:\n{topic_tldr.strip()}"),
    ]

    logger.info("Generating meme concept for category=%s", category)
    response = await llm.ainvoke(messages)

    raw_content = response.content if isinstance(response.content, str) else str(response.content)
    json_payload = _extract_json_payload(raw_content)

    try:
        parsed = json.loads(json_payload)
        validated = MemeConcept.model_validate(parsed)
    except ValueError as exc:
        logger.exception(
            "Failed to parse meme concept JSON: %s | Raw: %s",
            exc,
            raw_content,
            exc_info=True,
        )
        raise ValueError("LLM returned invalid meme concept JSON.") from exc

    return validated.model_dump()