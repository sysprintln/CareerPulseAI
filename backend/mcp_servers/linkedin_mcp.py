import asyncio
import os
import uuid
from typing import Any
import httpx
from mcp.server.fastmcp import FastMCP
from cache.redis_client import redis_cache
from config import settings

REDIS_LINKEDIN_AUTH_KEY = "auth:linkedin:credentials"
DEFAULT_TOKEN_TTL_SECONDS = 5_184_000  # 60 days

LINKEDIN_REGISTER_UPLOAD_URL = "https://api.linkedin.com/v2/assets?action=registerUpload"
LINKEDIN_UGC_POSTS_URL = "https://api.linkedin.com/v2/ugcPosts"
LINKEDIN_REST_POSTS_URL = "https://api.linkedin.com/rest/posts"
LINKEDIN_REST_VERSION = "202601"
FEEDSHARE_IMAGE_RECIPE = "urn:li:digitalmediaRecipe:feedshare-image"
LINKEDIN_VIDEO_UPLOAD_URL = "https://api.linkedin.com/rest/videos?action=initializeUpload"
LINKEDIN_VIDEO_FINALIZE_URL = "https://api.linkedin.com/rest/videos?action=finalizeUpload"
VIDEO_CHUNK_BYTES = 4 * 1024 * 1024

linkedin_mcp = FastMCP("LinkedIn_Publisher_MCP_Server")


def _linkedin_headers(access_token: str) -> dict[str, str]:
    """Build standard LinkedIn REST API headers."""
    return {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
    }


def _read_bytes_sync(path: str) -> bytes:
    """Read raw file bytes synchronously for worker-thread execution."""
    with open(path, "rb") as f:
        return f.read()


async def save_linkedin_credentials(
    access_token: str,
    author_urn: str,
    expires_in: int = DEFAULT_TOKEN_TTL_SECONDS,
) -> None:
    """Save LinkedIn credentials to Redis cache with a TTL."""
    clean_token = (access_token or "").strip()
    clean_urn = (author_urn or "").strip()
    if not clean_token or not clean_urn:
        raise ValueError("Both access_token and author_urn are required.")

    ttl = max(1, int(expires_in))
    await redis_cache.set_fast_cache(
        REDIS_LINKEDIN_AUTH_KEY,
        {"access_token": clean_token, "author_urn": clean_urn},
        ttl_seconds=ttl,
    )


async def get_linkedin_credentials() -> dict[str, str]:
    """Load credentials, with explicitly configured environment credentials taking priority."""
    configured_token = (getattr(settings, "LINKEDIN_ACCESS_TOKEN", "") or "").strip()
    configured_author_urn = (getattr(settings, "LINKEDIN_AUTHOR_URN", "") or "").strip()
    if configured_token and configured_author_urn:
        return {
            "access_token": configured_token,
            "author_urn": configured_author_urn,
        }
    cached: Any = await redis_cache.get_fast_cache(REDIS_LINKEDIN_AUTH_KEY)
    cached_token = (cached.get("access_token") or "").strip() if isinstance(cached, dict) else ""
    cached_urn = (cached.get("author_urn") or "").strip() if isinstance(cached, dict) else ""
    return {
        "access_token": configured_token or cached_token,
        "author_urn": configured_author_urn or cached_urn,
    }

async def _upload_binary_image(
    client: httpx.AsyncClient,
    access_token: str,
    author_urn: str,
    local_image_path: str,
) -> str:
    """Register a LinkedIn image asset and upload raw bytes to the returned URL."""
    register_payload = {
        "registerUploadRequest": {
            "recipes": [FEEDSHARE_IMAGE_RECIPE],
            "owner": author_urn,
            "serviceRelationships": [
                {
                    "relationshipType": "OWNER",
                    "identifier": "urn:li:userGeneratedContent",
                }
            ],
        }
    }

    resp = await client.post(
        LINKEDIN_REGISTER_UPLOAD_URL,
        headers=_linkedin_headers(access_token),
        json=register_payload,
    )
    resp.raise_for_status()
    data = resp.json()

    value = data.get("value") or {}
    upload_mechanism = (value.get("uploadMechanism") or {}).get(
        "com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest"
    ) or {}
    upload_url = upload_mechanism.get("uploadUrl")
    asset_urn = value.get("asset")

    if not upload_url or not asset_urn:
        raise ValueError("LinkedIn registerUpload response missing uploadUrl or asset URN.")

    binary_data = await asyncio.to_thread(_read_bytes_sync, local_image_path)
    put_resp = await client.put(
        upload_url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/octet-stream",
        },
        content=binary_data,
    )
    put_resp.raise_for_status()
    return str(asset_urn)


async def _upload_video(client: httpx.AsyncClient, access_token: str, author_urn: str, video_path: str) -> str:
    """Upload a video using LinkedIn's initialize, chunk upload, and finalize flow."""
    file_size = os.path.getsize(video_path)
    if file_size <= 0 or file_size > 500 * 1024 * 1024:
        raise ValueError("Video must be non-empty and no larger than 500 MB.")
    headers = {
        "Authorization": f"Bearer {access_token}",
        "LinkedIn-Version": LINKEDIN_REST_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }
    response = await client.post(
        LINKEDIN_VIDEO_UPLOAD_URL,
        headers=headers,
        json={"initializeUploadRequest": {
            "owner": author_urn,
            "fileSizeBytes": file_size,
            "uploadCaptions": False,
            "uploadThumbnail": False,
        }},
    )
    response.raise_for_status()
    value = (response.json() or {}).get("value") or {}
    video_urn = value.get("video")
    instructions = value.get("uploadInstructions") or []
    upload_token = value.get("uploadToken", "")
    if not video_urn or not instructions:
        raise ValueError("LinkedIn video upload response is missing its URN or upload instructions.")

    part_ids: list[str] = []
    with open(video_path, "rb") as source:
        for instruction in instructions:
            first = int(instruction["firstByte"])
            last = int(instruction["lastByte"])
            source.seek(first)
            chunk = source.read(last - first + 1)
            uploaded = await client.put(
                instruction["uploadUrl"],
                headers={"Content-Type": "application/octet-stream"},
                content=chunk,
            )
            uploaded.raise_for_status()
            etag = (uploaded.headers.get("etag") or "").strip().strip('"')
            if not etag:
                raise ValueError("LinkedIn video upload response is missing an ETag.")
            part_ids.append(etag)

    finalized = await client.post(
        LINKEDIN_VIDEO_FINALIZE_URL,
        headers=headers,
        json={"finalizeUploadRequest": {
            "video": video_urn,
            "uploadToken": upload_token,
            "uploadedPartIds": part_ids,
        }},
    )
    finalized.raise_for_status()
    return str(video_urn)

@linkedin_mcp.tool()
async def publish_linkedin_post(
    post_text: str,
    local_image_path: str | None = None,
    media_type: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Publish a text or image post to LinkedIn, or simulate when credentials are missing."""
    clean_text = (post_text or "").strip()
    if not clean_text:
        raise ValueError("post_text cannot be empty.")

    creds = await get_linkedin_credentials()
    access_token = (creds.get("access_token") or "").strip()
    author_urn = (creds.get("author_urn") or "").strip()

    if dry_run or not access_token or not author_urn:
        return {
            "status": "simulated_success",
            "linkedin_urn": f"urn:li:share:sim_{uuid.uuid4().hex[:10]}",
            "attached_image": local_image_path,
            "note": "Simulator active. Post outputted to terminal successfully.",
        }

    has_video = bool(local_image_path and os.path.isfile(local_image_path) and media_type == "video")
    has_image = bool(local_image_path and os.path.isfile(local_image_path) and not has_video)
    media_category = "NONE"
    media_list: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=30.0) as client:
        if has_image and local_image_path is not None:
            asset_urn = await _upload_binary_image(
                client, access_token, author_urn, local_image_path
            )
            media_category = "IMAGE"
            media_list.append(
                {
                    "status": "READY",
                    "media": asset_urn,
                    "title": {"text": "AI Content & Meme Engine Output"},
                }
            )

        if has_video and local_image_path:
            video_urn = await _upload_video(client, access_token, author_urn, local_image_path)
            video_payload = {
                "author": author_urn,
                "commentary": clean_text,
                "visibility": "PUBLIC",
                "distribution": {
                    "feedDistribution": "MAIN_FEED",
                    "targetEntities": [],
                    "thirdPartyDistributionChannels": [],
                },
                "content": {"media": {"title": "Uploaded video", "id": video_urn}},
                "lifecycleState": "PUBLISHED",
                "isReshareDisabledByAuthor": False,
            }
            response = await client.post(
                LINKEDIN_REST_POSTS_URL,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "LinkedIn-Version": LINKEDIN_REST_VERSION,
                    "X-Restli-Protocol-Version": "2.0.0",
                    "Content-Type": "application/json",
                },
                json=video_payload,
            )
            response.raise_for_status()
            urn = response.headers.get("x-restli-id")
            if not urn:
                try:
                    urn = (response.json() or {}).get("id")
                except Exception:
                    urn = None
            return {"status": "published", "linkedin_urn": urn, "attached_media": local_image_path}
        share_content: dict[str, Any] = {
            "shareCommentary": {"text": clean_text},
            "shareMediaCategory": media_category,
        }
        if media_list:
            share_content["media"] = media_list

        if has_image:
            payload = {
                "author": author_urn,
                "lifecycleState": "PUBLISHED",
                "specificContent": {
                    "com.linkedin.ugc.ShareContent": share_content,
                },
                "visibility": {
                    "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC",
                },
            }
            post_url = LINKEDIN_UGC_POSTS_URL
            post_headers = _linkedin_headers(access_token)
        else:
            payload = {
                "author": author_urn,
                "commentary": clean_text,
                "visibility": "PUBLIC",
                "distribution": {
                    "feedDistribution": "MAIN_FEED",
                    "targetEntities": [],
                    "thirdPartyDistributionChannels": [],
                },
                "lifecycleState": "PUBLISHED",
                "isReshareDisabledByAuthor": False,
            }
            post_url = LINKEDIN_REST_POSTS_URL
            post_headers = {
                "Authorization": f"Bearer {access_token}",
                "LinkedIn-Version": LINKEDIN_REST_VERSION,
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            }
        resp = await client.post(
            post_url,
            headers=post_headers,
            json=payload,
        )
        resp.raise_for_status()

        urn = resp.headers.get("x-restli-id")
        if not urn:
            try:
                urn = (resp.json() or {}).get("id")
            except Exception:
                urn = None

        return {
            "status": "published",
            "linkedin_urn": urn,
            "attached_image": local_image_path if has_image else None,
        }