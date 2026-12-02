import asyncio
from pathlib import Path
import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict


class KeyCheckSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    GROQ_API_KEY: str = ""
    GOOGLE_API_KEY: str = ""
    GROQ_MODEL: str = ""
    GEMINI_MODEL: str = ""


async def check_groq(client: httpx.AsyncClient, api_key: str, configured_model: str) -> None:
    if not api_key:
        print("[Groq] Missing GROQ_API_KEY in .env")
        return

    resp = await client.get(
        "https://api.groq.com/openai/v1/models",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    if resp.status_code == 401:
        print("[Groq] Invalid API key (401 Unauthorized)")
        return
    if resp.status_code != 200:
        print(f"[Groq] Unexpected status {resp.status_code}: {resp.text[:200]}")
        return

    models = [m.get("id", "") for m in resp.json().get("data", [])]
    print(f"[Groq] API key valid. {len(models)} models accessible.")
    if configured_model:
        print(f"[Groq] Configured GROQ_MODEL='{configured_model}' available: {configured_model in models}")
    print(f"[Groq] Sample model IDs: {models[:5]}")


async def check_gemini(client: httpx.AsyncClient, api_key: str, configured_model: str) -> None:
    if not api_key:
        print("[Gemini] Missing GOOGLE_API_KEY in .env")
        return

    resp = await client.get(
        "https://generativelanguage.googleapis.com/v1beta/models",
        params={"key": api_key},
    )
    if resp.status_code in (400, 403):
        print(f"[Gemini] Key check failed ({resp.status_code}): {resp.text[:200]}")
        return
    if resp.status_code != 200:
        print(f"[Gemini] Unexpected status {resp.status_code}: {resp.text[:200]}")
        return

    raw_names = [m.get("name", "") for m in resp.json().get("models", [])]
    normalized = [name.removeprefix("models/") for name in raw_names]
    target = configured_model.removeprefix("models/") if configured_model else ""

    print(f"[Gemini] API key valid. {len(normalized)} models returned.")
    if target:
        print(f"[Gemini] Configured GEMINI_MODEL='{target}' available: {target in normalized}")
    print(f"[Gemini] Sample model IDs: {normalized[:5]}")


async def main() -> None:
    cfg = KeyCheckSettings()
    async with httpx.AsyncClient(timeout=15.0) as client:
        await asyncio.gather(
            check_groq(client, cfg.GROQ_API_KEY, cfg.GROQ_MODEL),
            check_gemini(client, cfg.GOOGLE_API_KEY, cfg.GEMINI_MODEL),
        )


if __name__ == "__main__":
    asyncio.run(main())