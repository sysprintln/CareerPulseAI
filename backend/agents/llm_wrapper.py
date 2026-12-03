import asyncio
import concurrent.futures
import logging
from typing import Any, List, Optional, Union

from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
    Callbacks,
)
from langchain_core.caches import BaseCache
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.outputs import ChatResult
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from cache.rate_limiter import rate_limiter
from config import settings

logger = logging.getLogger("llm_wrapper")


def _groq_messages(messages: List[BaseMessage]) -> List[BaseMessage]:
    """Flatten prompts into the single user message required by the Groq model endpoint."""
    if len(messages) == 1 and isinstance(messages[0], HumanMessage):
        return messages

    prompt = "\n\n".join(
        f"{message.type.upper()} MESSAGE:\n{message.content}"
        for message in messages
    )
    return [HumanMessage(content=prompt)]


def _acquire_token_sync(provider_name: str, rpm_limit: int) -> float:
    """
    Safely executes the async rate limiter from synchronous LangChain calls
    without deadlocking if an event loop is already active in the current thread.
    """
    coro = rate_limiter.wait_for_token(
        provider_name=provider_name,
        max_requests_per_minute=rpm_limit,
    )
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(asyncio.run, coro).result()


class RateLimitedGroq(ChatGroq):
    """
    Subclass of LangChain's ChatGroq that acquires a distributed Redis
    rate-limit token before sending requests to Groq.
    """

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        tokens_remaining = await rate_limiter.wait_for_token(
            provider_name="groq",
            max_requests_per_minute=settings.GROQ_RPM_LIMIT,
        )
        logger.info(
            "Groq token acquired (async). Remaining bucket tokens: %.1f",
            tokens_remaining,
        )
        return await super()._agenerate(
            _groq_messages(messages), stop=stop, run_manager=run_manager, **kwargs
        )

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        tokens_remaining = _acquire_token_sync("groq", settings.GROQ_RPM_LIMIT)
        logger.info(
            "Groq token acquired (sync). Remaining bucket tokens: %.1f",
            tokens_remaining,
        )
        return super()._generate(
            _groq_messages(messages), stop=stop, run_manager=run_manager, **kwargs
        )


class RateLimitedGemini(ChatGoogleGenerativeAI):
    """
    Subclass of LangChain's ChatGoogleGenerativeAI that acquires a distributed
    Redis rate-limit token before sending requests to Gemini.
    """

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        tokens_remaining = await rate_limiter.wait_for_token(
            provider_name="gemini",
            max_requests_per_minute=settings.GEMINI_RPM_LIMIT,
        )
        logger.info(
            "Gemini token acquired (async). Remaining bucket tokens: %.1f",
            tokens_remaining,
        )
        return await super()._agenerate(
            messages, stop=stop, run_manager=run_manager, **kwargs
        )

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        tokens_remaining = _acquire_token_sync("gemini", settings.GEMINI_RPM_LIMIT)
        logger.info(
            "Gemini token acquired (sync). Remaining bucket tokens: %.1f",
            tokens_remaining,
        )
        return super()._generate(
            messages, stop=stop, run_manager=run_manager, **kwargs
        )


# LangChain's pinned model classes retain forward references to these types.
# Resolve them explicitly so subclasses remain constructible under Pydantic 2.11.
_LANGCHAIN_MODEL_TYPES = {
    "Union": Union,
    "BaseCache": BaseCache,
    "Callbacks": Callbacks,
}
RateLimitedGroq.model_rebuild(_types_namespace=_LANGCHAIN_MODEL_TYPES)
RateLimitedGemini.model_rebuild(_types_namespace=_LANGCHAIN_MODEL_TYPES)


def get_llm_factory(temperature: float = 0.7) -> Runnable[Any, BaseMessage]:
    """
    Constructs the primary Rate-Limited Groq model chained to a
    Rate-Limited Gemini fallback model using configured environment settings.
    """
    primary_llm = RateLimitedGroq(
        model=settings.GROQ_MODEL,
        api_key=settings.GROQ_API_KEY,
        temperature=temperature,
    )
    fallback_llm = RateLimitedGemini(
        model=settings.GEMINI_MODEL,
        google_api_key=settings.GOOGLE_API_KEY,
        temperature=temperature,
    )
    return primary_llm.with_fallbacks([fallback_llm])
