import httpx

from config import settings


async def publish_reddit_post(title: str, body: str) -> dict[str, str]:
    """Submit a text post through the Devvit app's secured external endpoint."""
    endpoint = settings.DEVVIT_REDDIT_ENDPOINT.strip()
    managed_token = settings.DEVVIT_REDDIT_MANAGED_TOKEN.strip()
    subreddit = settings.REDDIT_SUBREDDIT.strip().removeprefix("r/")
    if not endpoint or not managed_token or not subreddit:
        raise RuntimeError(
            "Reddit publishing needs DEVVIT_REDDIT_ENDPOINT, "
            "DEVVIT_REDDIT_MANAGED_TOKEN, and REDDIT_SUBREDDIT in backend .env."
        )
    if not endpoint.startswith("https://"):
        raise RuntimeError("DEVVIT_REDDIT_ENDPOINT must use HTTPS.")

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            endpoint,
            headers={
                "Authorization": f"bearer {managed_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={"title": title[:300], "body": body, "subreddit": subreddit},
        )
        response.raise_for_status()
        payload = response.json()

    if payload.get("error"):
        raise RuntimeError(f"Devvit Reddit publish failed: {payload['error']}")
    post_url = payload.get("url")
    if not post_url:
        raise RuntimeError("Devvit response did not include the published Reddit post URL.")
    return {"status": "published", "url": str(post_url)}
