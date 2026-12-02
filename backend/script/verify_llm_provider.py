import asyncio
import time
from langchain_core.messages import HumanMessage

from agents.llm_wrapper import get_llm_factory
from cache.redis_client import redis_cache
import warnings

warnings.filterwarnings(
    "ignore",
    message=r".*`google\.generativeai` package has ended.*",
    category=FutureWarning,
)

async def run_verification() -> None:
    print("Verifying rate-limited LLM fallback chain and Redis token tracking...\n")

    try:
        # 1. Verify Redis connectivity
        await redis_cache.client.ping()

        # 2. Build and test the rate-limited dual LLM factory
        print("Building rate-limited fallback LLM chain...")
        llm = get_llm_factory()
        print("LLM factory built successfully.")

        print("\nQuerying LLM fallback chain (primary + fallback)...")
        messages = [HumanMessage(content="Write a 10-word LinkedIn hook about AI scams.")]

        t0 = time.perf_counter()
        response = await llm.ainvoke(messages)
        t_elapsed = time.perf_counter() - t0

        content = (
            response.content.strip()
            if isinstance(response.content, str)
            else str(response.content)
        )
        print(f"LLM response received in {t_elapsed:.2f}s:")
        print(f"  '{content}'\n")

    except Exception as e:
        print(f"LLM wrapper check failed: {e}")
        print("Ensure valid GROQ_API_KEY or GOOGLE_API_KEY values are configured in .env.\n")

    finally:
        # 3. Inspect Redis token-bucket state and close connection pool cleanly
        try:
            groq_tokens = await redis_cache.client.hget("ratelimit:bucket:groq", "tokens")
            if groq_tokens is not None:
                print(f"Token-bucket status -> Remaining Groq tokens: {float(groq_tokens):.2f}")
            else:
                print("Token-bucket status -> Fresh Groq bucket initialized.")
        except Exception as e:
            print(f"Token-bucket status check failed: {e}")

        await redis_cache.close()

    print("\nLLM provider and rate-limiter verification complete.")


if __name__ == "__main__":
    asyncio.run(run_verification())