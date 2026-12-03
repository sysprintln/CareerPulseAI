import asyncio
import logging
import re
from typing import Any
import feedparser
import httpx
from mcp.server.fastmcp import FastMCP
from cache.redis_client import redis_cache
from mcp_servers.base_utils import clean_html_to_text, filter_and_cache_unseen_items

CACHE_KEY = "cache:mcp:ai_jobs"
CACHE_TTL_SECONDS = 7200
REMOTEOK_AI_URL = "https://remoteok.com/api?tags=ai,machine-learning,llm"
WWR_AI_RSS = "https://weworkremotely.com/categories/remote-programming-jobs.rss"
USER_AGENT = "linkedin-ai-influencer/1.0"

AI_JOB_KEYWORDS = (
    "ai",
    "ml",
    "machine learning",
    "llm",
    "genai",
    "nlp",
    "rag",
)
# Match whole words/phrases so substrings like "email" or "html" don't match "ml"
_AI_JOB_KEYWORD_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(kw) for kw in AI_JOB_KEYWORDS) + r")\b",
    re.IGNORECASE,
)

jobs_mcp = FastMCP("AI_Jobs_MCP_Server")
logger = logging.getLogger(__name__)


def _format_salary(job: dict[str, Any]) -> str:
    """Format salary range from RemoteOK job fields."""
    sal_min = job.get("salary_min")
    sal_max = job.get("salary_max")
    if isinstance(sal_min, (int, float)) and sal_min > 0:
        if isinstance(sal_max, (int, float)) and sal_max > 0:
            return f"${int(sal_min):,} - ${int(sal_max):,}"
        return f"${int(sal_min):,}+"
    return "Competitive"


async def _fetch_remoteok_jobs(
    client: httpx.AsyncClient,
    limit: int = 11,
) -> list[dict[str, Any]]:
    """Fetch AI/ML jobs from the RemoteOK JSON API."""
    try:
        resp = await client.get(REMOTEOK_AI_URL)
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("RemoteOK jobs request failed: %s", exc)
        return []

    # First element is a legal/metadata notice rather than a job posting
    postings = data[1:] if isinstance(data, list) and len(data) > 1 else []
    jobs: list[dict[str, Any]] = []

    for job in postings[:limit]:
        if not isinstance(job, dict):
            continue
        company = (job.get("company") or "").strip()
        role = (job.get("position") or "").strip()
        title = f"{role} at {company}".strip(" at") if (role or company) else ""
        tags = job.get("tags")
        safe_tags = list(tags[:5]) if isinstance(tags, list) else []

        jobs.append(
            {
                "source": "RemoteOK",
                "title": title,
                "company": company,
                "role": role,
                "salary": _format_salary(job),
                "tags": safe_tags,
                "url": (job.get("url") or job.get("apply_url") or "").strip(),
                "summary": clean_html_to_text(job.get("description", ""), max_chars=600),
                "category": "ai_jobs",
            }
        )

    return jobs


async def _fetch_wwr_jobs(
    client: httpx.AsyncClient,
    max_entries: int = 20,
) -> list[dict[str, Any]]:
    """Fetch matching AI/ML jobs from the WeWorkRemotely RSS feed."""
    try:
        resp = await client.get(WWR_AI_RSS)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("WeWorkRemotely jobs request failed: %s", exc)
        return []

    jobs: list[dict[str, Any]] = []
    for entry in parsed.entries[:max_entries]:
        title = (entry.get("title") or "").strip()
        raw_desc = entry.get("summary") or entry.get("description") or ""
        desc = clean_html_to_text(raw_desc, max_chars=600)

        if not _AI_JOB_KEYWORD_RE.search(f"{title} {desc}"):
            continue

        if ":" in title:
            company, role = [part.strip() for part in title.split(":", 1)]
            company = company or "Remote Co"
            role = role or title
        else:
            company = "Remote Co"
            role = title

        jobs.append(
            {
                "source": "WeWorkRemotely",
                "title": title,
                "company": company,
                "role": role,
                "salary": "Remote / Competitive",
                "tags": ["Remote", "AI"],
                "url": (entry.get("link") or "").strip(),
                "summary": desc,
                "category": "ai_jobs",
            }
        )

    return jobs


@jobs_mcp.tool()
async def fetch_ai_jobs(
    force_refresh: bool = False,
    max_items: int = 8,
) -> list[dict[str, Any]]:
    """Fetch active AI/ML job opportunities from cache or remote job boards."""
    if max_items <= 0:
        logger.warning("Ignoring invalid max_items=%s", max_items)
        return []

    try:
        if not force_refresh:
            cached = await redis_cache.get_fast_cache(CACHE_KEY)
            if cached:
                logger.info("Returning %d cached AI jobs", min(len(cached), max_items))
                return cached[:max_items]

        headers = {"User-Agent": USER_AGENT}
        async with httpx.AsyncClient(
            timeout=12.0,
            headers=headers,
            follow_redirects=True,
        ) as client:
            remoteok_jobs, wwr_jobs = await asyncio.gather(
                _fetch_remoteok_jobs(client),
                _fetch_wwr_jobs(client),
            )

        raw_jobs: list[dict[str, Any]] = [*remoteok_jobs, *wwr_jobs]
        fresh_jobs = await filter_and_cache_unseen_items(
            CACHE_KEY,
            raw_jobs,
            ttl_seconds=CACHE_TTL_SECONDS,
        )
        logger.info("Fetched %d fresh AI jobs", len(fresh_jobs))
        return fresh_jobs[:max_items]
    except Exception:
        logger.exception("AI jobs scraper failed")
        return []
