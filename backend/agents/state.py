from typing import Literal, TypedDict

PostCategory = Literal["ai_news", "ai_jobs", "ai_scam", "tech_meme"]
MemeMode = Literal["template", "ai_custom"]
PostStatus = Literal["drafting", "pending_review", "approved", "published"]


class PostState(TypedDict):
    """State definition for the LinkedIn post generation and review workflow."""

    # Core metadata & source content
    thread_id: str
    category: PostCategory
    topic: str | None
    source_title: str
    source_url: str
    published_at: str
    source_tldr: str  # 5-bullet dense summary from Gemini/Groq

    # Generation & RAG context
    rag_style_examples: list[str]  # Retrieved from pgvector viral_style_examples
    draft_text: str  # Organic-spaced LinkedIn post copy

    # Meme configuration & assets
    meme_mode: MemeMode | None
    meme_template_id: str | None
    meme_top_text: str | None
    meme_bottom_text: str | None
    meme_local_path: str | None  # Local file path for LinkedIn API upload
    meme_web_url: str | None
    upload_media_path: str | None
    upload_media_type: str | None  # image or video
    upload_media_url: str | None

    # Human-in-the-loop (HITL) & publishing state
    human_feedback: str | None  # Latest instruction from React chat UI
    revision_count: int
    include_image: bool
    publish_linkedin: bool
    publish_reddit: bool
    auto_approve: bool
    status: PostStatus
    linkedin_urn: str | None