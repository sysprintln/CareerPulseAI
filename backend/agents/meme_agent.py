import json
import logging
import re
from typing import Any, Dict, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, field_validator

from agents.llm_wrapper import get_llm_factory
from services.meme_catalog import MEME_TEMPLATE_IDS

logger = logging.getLogger("Meme_Agent")

ALLOWED_TEMPLATES = MEME_TEMPLATE_IDS
_TEMPLATE_LIST = ", ".join(ALLOWED_TEMPLATES)

SYSTEM_PROMPT = f"""You are a social media manager and tech meme creator.
Read the topic summary and produce a funny, source-specific technology meme concept.
Return ONLY one valid JSON object with no surrounding prose or markdown fences.

Use this schema:
{{
  "mode": "template",
  "template_id": "two_buttons",
  "top_text": "Short setup, at most 12 words",
  "bottom_text": "Specific punchline, at most 12 words",
  "ai_image_prompt": null,
  "linkedin_caption": "Short, engaging LinkedIn caption."
}}

Rules:
- "mode" must be "template" or "ai_custom".
- For "template", choose exactly one template_id from: {_TEMPLATE_LIST}.
- Choose a layout that fits the joke: contrast, distraction, dilemma, escalation, debugging, deployment, or expectation versus reality.
- Keep both captions punchy, conversational, source-specific, and under 12 words. The bottom caption should deliver the joke.
- Preserve source facts. Do not invent claims, use personal insults, or put long text in the image prompt.
- For "ai_custom", provide a detailed image prompt with no text in the image and set template_id to null.
"""


class MemeConcept(BaseModel):
    mode: Literal["template", "ai_custom"] = "template"
    template_id: str | None = "two_buttons"
    top_text: str = Field(..., min_length=1)
    bottom_text: str = Field(..., min_length=1)
    ai_image_prompt: str | None = None
    linkedin_caption: str = Field(..., min_length=1)

    @field_validator("template_id")
    @classmethod
    def validate_template_id(cls, value: str | None, info):
        if value is not None and value not in ALLOWED_TEMPLATES:
            raise ValueError(f"template_id must be one of {ALLOWED_TEMPLATES}")
        if info.data.get("mode", "template") == "template" and value is None:
            raise ValueError("template mode requires a template_id")
        return value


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
    """Return a concise local meme when both model providers are unavailable."""
    normalized = re.sub(r"\s+", " ", topic_tldr).strip()
    words = normalized.split()
    subject = " ".join(words[:7]).rstrip(".,:;!?") or "the latest tech change"
    return MemeConcept(
        mode="template",
        template_id="two_buttons",
        top_text=f"SHIP {subject.upper()}",
        bottom_text="ADD TESTS, LOGGING, AND A ROLLBACK",
        linkedin_caption="The demo is the easy part. Production is where the real engineering begins.",
    )


def _parse_meme_concept(raw_content: Any) -> MemeConcept:
    if not isinstance(raw_content, str):
        raise ValueError(f"Expected text response, got {type(raw_content).__name__}.")
    return MemeConcept.model_validate(json.loads(_extract_json_payload(raw_content)))


async def generate_meme_concept(topic_tldr: str, category: str) -> Dict[str, Any]:
    """Generate and validate a meme concept, with one retry and a local fallback."""
    if not topic_tldr.strip():
        raise ValueError("topic_tldr must not be empty.")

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
                    "Return one valid JSON object only. Use a template_id from the listed catalog, "
                    "or set mode to ai_custom and template_id to null. Keep captions short."
                )))
                continue
            logger.exception("Meme concept generation failed after retry: %s", exc)
            logger.warning("Using local meme concept fallback.")
            return _fallback_meme_concept(topic_tldr).model_dump()
