import asyncio
import logging
import re
from typing import Any
import feedparser
import httpx
from mcp.server.fastmcp import FastMCP
from cache.redis_client import redis_cache
from mcp_servers.base_utils import clean_html_to_text, filter_and_cache_unseen_items, normalize_published_at

CACHE_KEY = "cache:mcp:ai_jobs:india:v1"
CACHE_TTL_SECONDS = 7200
JOB_DEDUP_NAMESPACE = "published:ai_jobs"
REMOTEOK_AI_URL = "https://remoteok.com/api?tags=ai,machine-learning,llm"
JOBICY_AI_URL = "https://jobicy.com/api/v2/remote-jobs?count=50&tag=ai"
REMOTIVE_AI_URLS = (
    "https://remotive.com/api/remote-jobs?search=artificial%20intelligence&limit=100",
    "https://remotive.com/api/remote-jobs?search=machine%20learning&limit=100",
)
WWR_AI_RSS = "https://weworkremotely.com/categories/remote-programming-jobs.rss"
USER_AGENT = "linkedin-ai-influencer/1.0"

INDIA_LOCATION_RE = re.compile(
    r"\b(india|indian|bengaluru|bangalore|mumbai|new delhi|delhi|gurugram|gurgaon|"
    r"hyderabad|pune|chennai|kolkata|noida|ahmedabad|jaipur|kochi)\b",
    re.IGNORECASE,
)
WORLDWIDE_REMOTE_RE = re.compile(
    r"\b(worldwide|anywhere|global remote|remote - global|remote worldwide)\b",
    re.IGNORECASE,
)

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
    """Fetch AI/ML jobs from RemoteOK, prioritizing India and India-eligible remote roles."""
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

    for job in postings[: max(limit, 50)]:
        if not isinstance(job, dict):
            continue
        company = (job.get("company") or "").strip()
        role = (job.get("position") or "").strip()
        title = f"{role} at {company}".strip(" at") if (role or company) else ""
        tags = job.get("tags")
        safe_tags = list(tags[:5]) if isinstance(tags, list) else []
        location = (job.get("location") or "").strip()
        summary = clean_html_to_text(job.get("description", ""), max_chars=600)
        location_context = f"{location} {title} {summary} {' '.join(map(str, safe_tags))}"
        is_india = bool(INDIA_LOCATION_RE.search(location_context))
        is_worldwide_remote = bool(WORLDWIDE_REMOTE_RE.search(location_context))
        if not is_india and not is_worldwide_remote:
            continue
        verified_location = location or ("India" if is_india else "Remote, worldwide")
        summary = f"Location: {verified_location}. {summary}".strip()

        jobs.append(
            {
                "source": "RemoteOK",
                "title": title,
                "company": company,
                "role": role,
                "location": verified_location,
                "salary": _format_salary(job),
                "tags": safe_tags,
                "url": (job.get("url") or job.get("apply_url") or "").strip(),
                "summary": summary,
                "published_at": normalize_published_at(job.get("date") or job.get("epoch") or job.get("created_at")),
                "category": "ai_jobs",
                "india_priority": 0 if is_india else 1,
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
        is_india = bool(INDIA_LOCATION_RE.search(f"{title} {desc}"))
        is_worldwide_remote = bool(WORLDWIDE_REMOTE_RE.search(f"{title} {desc}"))
        if not is_india and not is_worldwide_remote:
            continue

        if ":" in title:
            company, role = [part.strip() for part in title.split(":", 1)]
            company = company or "Remote Co"
            role = role or title
        else:
            company = "Remote Co"
            role = title

        location = "India" if is_india else "Remote, worldwide"
        desc = f"Location: {location}. {desc}".strip()
        jobs.append(
            {
                "source": "WeWorkRemotely",
                "title": title,
                "company": company,
                "role": role,
                "location": location,
                "salary": "Remote / Competitive",
                "tags": ["Remote", "AI"],
                "url": (entry.get("link") or "").strip(),
                "summary": desc,
                "published_at": normalize_published_at(entry.get("published_parsed") or entry.get("updated_parsed") or entry.get("published") or entry.get("updated")),
                "category": "ai_jobs",
                "india_priority": 0 if is_india else 1,
            }
        )

    return jobs


async def _fetch_jobicy_jobs(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """Fetch AI-tagged remote jobs from Jobicy."""
    try:
        response = await client.get(JOBICY_AI_URL)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Jobicy jobs request failed: %s", exc)
        return []

    jobs: list[dict[str, Any]] = []
    for job in (payload.get("jobs") or []) if isinstance(payload, dict) else []:
        title = (job.get("jobTitle") or "").strip()
        company = (job.get("companyName") or "").strip()
        description = clean_html_to_text(
            job.get("jobDescription") or job.get("jobExcerpt") or "", max_chars=800
        )
        location = str(job.get("jobGeo") or "").strip()
        tags = job.get("jobIndustry") or []
        tag_text = " ".join(map(str, tags)) if isinstance(tags, list) else str(tags)
        context = f"{title} {description} {tag_text}"
        if not title or not _AI_JOB_KEYWORD_RE.search(context):
            continue

        is_india = bool(INDIA_LOCATION_RE.search(location))
        is_worldwide = bool(WORLDWIDE_REMOTE_RE.search(location)) or bool(
            re.search(r"\banywhere\b", location, re.IGNORECASE)
        )
        if not is_india and not is_worldwide:
            continue

        jobs.append({
            "source": "Jobicy",
            "title": title,
            "company": company,
            "role": title,
            "location": location or ("India" if is_india else "Remote, worldwide"),
            "salary": (job.get("salary") or "Remote / Competitive"),
            "tags": tags if isinstance(tags, list) else [],
            "url": (job.get("url") or "").strip(),
            "summary": f"Location: {location}. {description}".strip(),
            "published_at": normalize_published_at(job.get("pubDate") or job.get("datePosted")),
            "category": "ai_jobs",
            "india_priority": 0 if is_india else 1,
        })
    return jobs


async def _fetch_remotive_jobs(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """Fetch AI and machine-learning roles from Remotive."""
    batches = await asyncio.gather(
        *(client.get(url) for url in REMOTIVE_AI_URLS),
        return_exceptions=True,
    )
    jobs: list[dict[str, Any]] = []
    for response in batches:
        if isinstance(response, Exception):
            logger.warning("Remotive jobs request failed: %s", response)
            continue
        try:
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Remotive jobs response invalid: %s", exc)
            continue

        for job in (payload.get("jobs") or []) if isinstance(payload, dict) else []:
            title = (job.get("title") or "").strip()
            company = (job.get("company_name") or "").strip()
            description = clean_html_to_text(job.get("description") or "", max_chars=800)
            location = (job.get("candidate_required_location") or "").strip()
            tags = job.get("tags") or []
            tag_text = " ".join(map(str, tags)) if isinstance(tags, list) else str(tags)
            context = f"{title} {description} {tag_text}"
            if not title or not _AI_JOB_KEYWORD_RE.search(context):
                continue

            is_india = bool(INDIA_LOCATION_RE.search(location))
            is_worldwide = bool(WORLDWIDE_REMOTE_RE.search(location)) or bool(
                re.search(r"\banywhere\b", location, re.IGNORECASE)
            )
            if not is_india and not is_worldwide:
                continue

            jobs.append({
                "source": "Remotive",
                "title": title,
                "company": company,
                "role": title,
                "location": location or ("India" if is_india else "Remote, worldwide"),
                "salary": (job.get("salary") or "Remote / Competitive"),
                "tags": tags if isinstance(tags, list) else [],
                "url": (job.get("url") or "").strip(),
                "summary": f"Location: {location}. {description}".strip(),
                "published_at": normalize_published_at(job.get("publication_date")),
                "category": "ai_jobs",
                "india_priority": 0 if is_india else 1,
            })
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
            remoteok_jobs, wwr_jobs, jobicy_jobs, remotive_jobs = await asyncio.gather(
                _fetch_remoteok_jobs(client),
                _fetch_wwr_jobs(client),
                _fetch_jobicy_jobs(client),
                _fetch_remotive_jobs(client),
            )

        raw_jobs: list[dict[str, Any]] = [
            *remoteok_jobs, *wwr_jobs, *jobicy_jobs, *remotive_jobs
        ]
        raw_jobs.sort(key=lambda job: job.get("india_priority", 1))
        for job in raw_jobs:
            job.pop("india_priority", None)
        fresh_jobs = await filter_and_cache_unseen_items(
            CACHE_KEY,
            raw_jobs,
            ttl_seconds=CACHE_TTL_SECONDS,
            seen_namespace=JOB_DEDUP_NAMESPACE,
        )
        logger.info("Fetched %d fresh India-focused AI jobs", len(fresh_jobs))
        return fresh_jobs[:max_items]
    except Exception:
        logger.exception("AI jobs scraper failed")
        return []
