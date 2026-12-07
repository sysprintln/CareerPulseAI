import asyncio
import logging
import re
from typing import Any
import feedparser
import httpx
from mcp.server.fastmcp import FastMCP
from cache.redis_client import redis_cache
from mcp_servers.base_utils import clean_html_to_text, filter_and_cache_unseen_items, normalize_published_at

CACHE_KEY = "cache:mcp:ai_jobs:location-priority:v3"
CACHE_TTL_SECONDS = 7200
JOB_DEDUP_NAMESPACE = "published:ai_jobs"
REMOTEOK_AI_URL = "https://remoteok.com/api?tags=ai,machine-learning,llm"
JOBICY_AI_URL = "https://jobicy.com/api/v2/remote-jobs?count=50&tag=ai"
REMOTIVE_AI_URLS = (
    "https://remotive.com/api/remote-jobs?search=artificial%20intelligence&limit=100",
    "https://remotive.com/api/remote-jobs?search=machine%20learning&limit=100",
)
WWR_AI_RSS = "https://weworkremotely.com/categories/remote-programming-jobs.rss"
HIMALAYAS_AI_URL = "https://himalayas.app/jobs/api?limit=50"
ARBEITNOW_JOBS_URL = "https://www.arbeitnow.com/api/job-board-api"
USER_AGENT = "linkedin-ai-influencer/1.0"

INDIA_LOCATION_RE = re.compile(
    r"\b(india|indian|bengaluru|bangalore|mumbai|new delhi|delhi|gurugram|gurgaon|"
    r"hyderabad|pune|chennai|kolkata|noida|ahmedabad|jaipur|kochi)\b",
    re.IGNORECASE,
)
WORLDWIDE_REMOTE_RE = re.compile(
    r"\b(worldwide|anywhere|global remote|remote - global|remote worldwide|remote)\b",
    re.IGNORECASE,
)
VISA_SPONSORSHIP_RE = re.compile(
    r"\b(visa sponsorship|sponsorship available|sponsor(?:s|ing)? (?:a )?visa|"
    r"will sponsor|visa support|h-?1b sponsorship)\b",
    re.IGNORECASE,
)
VISA_NOT_SPONSORED_RE = re.compile(
    r"\b(?:does not|do not|will not|cannot|can't|unable to) sponsor(?:s|ing)?\b|"
    r"\bno visa sponsorship\b|\bvisa sponsorship is not available\b",
    re.IGNORECASE,
)
REMOTE_JOB_SOURCES = {"RemoteOK", "WeWorkRemotely", "Jobicy", "Remotive", "Himalayas"}
PAKISTAN_LOCATION_RE = re.compile(
    r"\b(pakistan|pakistani|islamabad|karachi|lahore|rawalpindi|faisalabad)\b",
    re.IGNORECASE,
)
LOCATION_PRIORITY_PATTERNS = (
    re.compile(r"\b(india|indian|bengaluru|bangalore|mumbai|new delhi|delhi|gurugram|gurgaon|hyderabad|pune|chennai|kolkata|noida|ahmedabad|jaipur|kochi)\b", re.IGNORECASE),
    re.compile(r"\b(australia|australian|sydney|melbourne|brisbane|perth|adelaide)\b", re.IGNORECASE),
    re.compile(r"\b(europe|european|eu|united kingdom|uk|britain|england|scotland|ireland|france|germany|spain|italy|netherlands|sweden|norway|denmark|finland|poland|portugal|switzerland|austria|belgium|greece|romania|czechia|hungary|ukraine)\b", re.IGNORECASE),
    re.compile(r"\b(canada|canadian|toronto|vancouver|montreal|ottawa|calgary)\b", re.IGNORECASE),
    re.compile(r"\b(united states|usa|u\.s\.a\.|u\.s\.|us|american|new york|california|texas|seattle|boston|chicago)\b", re.IGNORECASE),
    re.compile(r"\b(gulf|gcc|uae|united arab emirates|dubai|abu dhabi|saudi arabia|saudi|qatar|doha|kuwait|bahrain|oman|muscat)\b", re.IGNORECASE),
)

AI_JOB_KEYWORDS = (
    "ai",
    "ml",
    "machine learning",
    "data science",
    "data scientist",
    "llm",
    "genai",
    "nlp",
    "rag",
    "artificial intelligence",
    "deep learning",
    "computer vision",
)
# Match whole words/phrases so substrings like "email" or "html" don't match "ml"
_AI_JOB_KEYWORD_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(kw) for kw in AI_JOB_KEYWORDS) + r")\b",
    re.IGNORECASE,
)


def _location_priority(job: dict[str, Any]) -> int:
    """Return configured country-region rank; unrestricted remote roles rank after regions."""
    context = " ".join(
        str(value or "")
        for value in (job.get("location"), job.get("title"), job.get("summary"), job.get("tags"))
    )
    if PAKISTAN_LOCATION_RE.search(context):
        return 999
    for rank, pattern in enumerate(LOCATION_PRIORITY_PATTERNS):
        if pattern.search(context):
            return rank
    if job.get("remote") or WORLDWIDE_REMOTE_RE.search(context):
        return len(LOCATION_PRIORITY_PATTERNS)
    return len(LOCATION_PRIORITY_PATTERNS) + 1


def _annotate_job(job: dict[str, Any]) -> dict[str, Any]:
    """Add remote status, location rank, and explicit visa-sponsorship metadata."""
    context = " ".join(
        str(value or "")
        for value in (job.get("title"), job.get("summary"), job.get("location"), job.get("tags"))
    )
    visa_context = f"{context} {job.pop('_visa_text', '')}"
    if VISA_NOT_SPONSORED_RE.search(visa_context):
        sponsorship = "no"
    elif VISA_SPONSORSHIP_RE.search(visa_context):
        sponsorship = "yes"
    else:
        sponsorship = "not stated"

    source = str(job.get("source") or "")
    remote = bool(job.get("remote")) or source in REMOTE_JOB_SOURCES or bool(WORLDWIDE_REMOTE_RE.search(context))
    job["remote"] = remote
    job["visa_sponsorship"] = sponsorship
    job["summary"] = f"{job.get('summary', '').strip()} Visa sponsorship: {sponsorship}.".strip()
    return job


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
        verified_location = location or ("India" if is_india else "Remote (location unrestricted)")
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
                "_visa_text": f"{title} {location} {clean_html_to_text(job.get('description', ''), max_chars=4000)}",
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
                "_visa_text": f"{title} {clean_html_to_text(raw_desc, max_chars=4000)}",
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
            job.get("jobDescription") or job.get("jobExcerpt") or "", max_chars=2400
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

        jobs.append({
            "source": "Jobicy",
            "title": title,
            "company": company,
            "role": title,
            "location": location or ("India" if is_india else "Remote (location unrestricted)"),
            "salary": (job.get("salary") or "Remote / Competitive"),
            "tags": tags if isinstance(tags, list) else [],
            "url": (job.get("url") or "").strip(),
            "summary": f"Location: {location or 'Location not stated'}. {description}".strip(),
            "_visa_text": f"{title} {location} {description}",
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
            description = clean_html_to_text(job.get("description") or "", max_chars=2400)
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

            jobs.append({
                "source": "Remotive",
                "title": title,
                "company": company,
                "role": title,
                "location": location or ("India" if is_india else "Remote (location unrestricted)"),
                "salary": (job.get("salary") or "Remote / Competitive"),
                "tags": tags if isinstance(tags, list) else [],
                "url": (job.get("url") or "").strip(),
                "summary": f"Location: {location or 'Location not stated'}. {description}".strip(),
                "_visa_text": f"{title} {location} {description}",
                "published_at": normalize_published_at(job.get("publication_date")),
                "category": "ai_jobs",
                "india_priority": 0 if is_india else 1,
            })
    return jobs


async def _fetch_himalayas_jobs(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """Fetch AI jobs from Himalayas, honoring explicit country restrictions."""
    try:
        response = await client.get(HIMALAYAS_AI_URL)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Himalayas jobs request failed: %s", exc)
        return []

    jobs: list[dict[str, Any]] = []
    records = payload.get("jobs", []) if isinstance(payload, dict) else []
    for job in records:
        title = str(job.get("title") or "").strip()
        excerpt = clean_html_to_text(job.get("excerpt") or "", max_chars=600)
        description = clean_html_to_text(job.get("description") or "", max_chars=2400)
        categories = job.get("categories") or []
        parent_categories = job.get("parentCategories") or []
        category_text = " ".join(map(str, [*categories, *parent_categories]))
        if not title or not _AI_JOB_KEYWORD_RE.search(f"{title} {category_text}"):
            continue

        restrictions = job.get("locationRestrictions") or []
        restriction_text = " ".join(map(str, restrictions))
        location_context = f"{restriction_text} {excerpt}"
        is_india = bool(INDIA_LOCATION_RE.search(location_context))
        is_worldwide = bool(WORLDWIDE_REMOTE_RE.search(location_context))
        location = (
            restriction_text if is_india and restriction_text
            else "India-eligible remote" if is_india
            else "Remote, worldwide" if is_worldwide
            else ", ".join(map(str, restrictions)) if restrictions
            else "Remote (location unrestricted)"
        )
        url = str(job.get("applicationLink") or job.get("guid") or "").strip()
        if not url:
            continue
        minimum, maximum = job.get("minSalary"), job.get("maxSalary")
        salary = f"{job.get('currency') or ''} {minimum} - {maximum}" if minimum and maximum else "Remote / Competitive"
        jobs.append({
            "source": "Himalayas", "title": title,
            "company": str(job.get("companyName") or "").strip(), "role": title,
            "location": location, "salary": salary.strip(),
            "tags": [str(value) for value in [*categories, *parent_categories][:8]],
            "url": url, "summary": f"Location: {location}. {excerpt or description}".strip(),
            "_visa_text": f"{excerpt} {description}",
            "published_at": normalize_published_at(job.get("pubDate")),
            "category": "ai_jobs", "india_priority": 0 if is_india else 1,
        })
    return jobs


async def _fetch_arbeitnow_jobs(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """Fetch AI/ML jobs from Arbeitnow, limited to India or explicitly worldwide remote."""
    try:
        response = await client.get(ARBEITNOW_JOBS_URL)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Arbeitnow jobs request failed: %s", exc)
        return []

    jobs: list[dict[str, Any]] = []
    records = payload.get("data", []) if isinstance(payload, dict) else []
    for job in records:
        title = str(job.get("title") or "").strip()
        description = clean_html_to_text(job.get("description") or "", max_chars=2400)
        tags = job.get("tags") or []
        if not title or not _AI_JOB_KEYWORD_RE.search(f"{title} {' '.join(map(str, tags))}"):
            continue

        location = str(job.get("location") or "").strip()
        location_context = location
        is_india = bool(INDIA_LOCATION_RE.search(location_context))
        is_worldwide = bool(WORLDWIDE_REMOTE_RE.search(location_context))

        url = str(job.get("url") or "").strip()
        if not url:
            continue
        jobs.append({
            "source": "Arbeitnow", "title": title,
            "company": str(job.get("company_name") or "").strip(), "role": title,
            "location": location or ("India" if is_india else "Remote (location unrestricted)"),
            "salary": "Remote / Competitive", "tags": [str(tag) for tag in tags[:8]],
            "url": url, "summary": f"Location: {location or 'Location not stated'}. {description}".strip(),
            "remote": bool(job.get("remote")),
            "_visa_text": description,
            "published_at": normalize_published_at(job.get("created_at")),
            "category": "ai_jobs", "india_priority": 0 if is_india else 1,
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
            source_results = await asyncio.gather(
                _fetch_remoteok_jobs(client),
                _fetch_wwr_jobs(client),
                _fetch_jobicy_jobs(client),
                _fetch_remotive_jobs(client),
                _fetch_himalayas_jobs(client),
                _fetch_arbeitnow_jobs(client),
                return_exceptions=True,
            )

        source_names = ("RemoteOK", "WeWorkRemotely", "Jobicy", "Remotive", "Himalayas", "Arbeitnow")
        source_jobs: list[list[dict[str, Any]]] = []
        for source_name, result in zip(source_names, source_results):
            if isinstance(result, Exception):
                logger.warning("%s jobs source failed: %s", source_name, result)
                source_jobs.append([])
            else:
                source_jobs.append(result)

        raw_jobs: list[dict[str, Any]] = [job for source_batch in source_jobs for job in source_batch]
        for job in raw_jobs:
            _annotate_job(job)
        raw_jobs = [job for job in raw_jobs if _location_priority(job) < 999]
        raw_jobs.sort(
            key=lambda job: (
                not job.get("remote", False),
                _location_priority(job),
                job.get("india_priority", 1),
            ),
        )
        for job in raw_jobs:
            job.pop("india_priority", None)
        fresh_jobs = await filter_and_cache_unseen_items(
            CACHE_KEY,
            raw_jobs,
            ttl_seconds=CACHE_TTL_SECONDS,
        )
        remote_jobs = [job for job in fresh_jobs if job.get("remote")]
        selected_jobs = remote_jobs if remote_jobs else fresh_jobs
        logger.info(
            "Fetched %d fresh AI jobs (%d remote; using %s tier)",
            len(fresh_jobs),
            len(remote_jobs),
            "remote" if remote_jobs else "location-unrestricted fallback",
        )
        return selected_jobs[:max_items]
    except Exception:
        logger.exception("AI jobs scraper failed")
        return []
