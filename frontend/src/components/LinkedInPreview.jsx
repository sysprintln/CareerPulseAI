import React, { useState, useEffect } from "react";
import axios from "axios";
import { API_BASE } from "../api";
import {
  Globe,
  ThumbsUp,
  MessageSquare,
  Repeat,
  Send,
  Edit3,
  RotateCcw,
  Check,
  Copy,
  Hash,
  Plus,
  X,
} from "lucide-react";

const HOOK_FOLD_LIMIT = 210;
const LINKEDIN_MAX_CHARS = 3000;
const CATEGORY_LABELS = {
  ai_news: "AI News",
  ai_jobs: "AI Jobs",
  ai_scam: "Scam Alert",
  tech_meme: "Tech Meme",
};

export default function LinkedInPreview({ draft, manualText = "", setManualText, uploadedMedia, setUploadedMedia, includeImage, setIncludeImage }) {
  const [isEditingManual, setIsEditingManual] = useState(false);
  const [copied, setCopied] = useState(false);
  const [uploadingMedia, setUploadingMedia] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [hashtagInput, setHashtagInput] = useState("");

  // Sync manualText only when switching to a different draft or revision
  useEffect(() => {
    if (draft) {
      setManualText(draft.draft_text || "");
      setIsEditingManual(false);
    }
  }, [draft?.thread_id, draft?.revision_count, draft?.draft_text, setManualText]);

  if (!draft) {
    return (
      <div className="flex-1 flex items-center justify-center bg-slate-950 text-slate-400 text-sm p-6 text-center">
        Select a pending draft from the left sidebar to preview &amp; review.
      </div>
    );
  }

  const isModified = manualText !== (draft.draft_text || "");
  const hashtags = [...new Set(manualText.match(/#[\p{L}\p{N}_]+/gu) || [])];
  const hashtagContext = `${manualText} ${draft.source_title || ""} ${draft.category || ""}`.toLowerCase();
  const hashtagSuggestions = [
    ["#ArtificialIntelligence", /\b(ai|artificial intelligence|llm|machine learning|gpt|claude|gemini)\b/],
    ["#TechNews", /\b(news|launch|release|update|technology|tech)\b/],
    ["#Crypto", /\b(crypto|cryptocurrency|blockchain|bitcoin|ethereum|web3)\b/],
    ["#Bitcoin", /\b(bitcoin|btc)\b/],
    ["#Startups", /\b(startup|founder|funding|venture capital)\b/],
    ["#Cybersecurity", /\b(security|cybersecurity|privacy|hacked|breach)\b/],
    ["#Innovation", /\b(innovation|future|research|breakthrough)\b/],
    ["#SoftwareEngineering", /\b(developer|software|engineer|coding|programming)\b/],
  ].filter(([tag, pattern]) => pattern.test(hashtagContext) && !hashtags.some((current) => current.toLowerCase() === tag.toLowerCase())).map(([tag]) => tag).slice(0, 5);

  const addHashtag = (rawValue) => {
    const normalized = rawValue.trim().replace(/^#+/, "").replace(/[^\p{L}\p{N}_]/gu, "");
    if (!normalized) return;
    const tag = `#${normalized}`;
    if (hashtags.some((current) => current.toLowerCase() === tag.toLowerCase())) {
      setHashtagInput("");
      return;
    }
    setManualText(`${manualText.trimEnd()}${manualText.trim() ? "\n\n" : ""}${tag}`);
    setHashtagInput("");
  };

  const removeHashtag = (tag) => {
    const escaped = tag.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const updated = manualText.replace(new RegExp(`(^|\\s)${escaped}(?=\\s|$)`, "gi"), "$1").replace(/\n{3,}/g, "\n\n").trim();
    setManualText(updated);
  };
  const hasBoldMarkers = manualText.includes("**");
  const isTruncated = manualText.length > HOOK_FOLD_LIMIT;
  const hookPreview = manualText.slice(0, HOOK_FOLD_LIMIT);
  const charCount = manualText.length;
  const isOverLimit = charCount > LINKEDIN_MAX_CHARS;

  const mediaUrl = uploadedMedia?.removed ? draft.meme_web_url : (uploadedMedia?.media_url || draft.upload_media_url || draft.meme_web_url);
  const mediaType = uploadedMedia?.media_type || draft.upload_media_type || "image";
  const previewUrl = mediaUrl
    ? `${mediaUrl.startsWith("http") ? "" : API_BASE}${mediaUrl}?t=${draft.revision_count ?? 0}`
    : null;

  const handleMediaUpload = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setUploadingMedia(true);
    setUploadError("");
    try {
      const formData = new FormData();
      formData.append("file", file);
      const { data } = await axios.post(
        `${API_BASE}/api/workflows/${draft.thread_id}/media`,
        formData,
        { withCredentials: true }
      );
      setUploadedMedia?.(data);
      setIncludeImage?.(true);
    } catch (error) {
      setUploadError(error.response?.data?.detail || "Media upload failed.");
    } finally {
      setUploadingMedia(false);
    }
  };

  const handleRemoveUploadedMedia = async () => {
    try {
      await axios.delete(`${API_BASE}/api/workflows/${draft.thread_id}/media`, { withCredentials: true });
      setUploadedMedia?.({ removed: true });
      setIncludeImage?.(true);
    } catch (error) {
      setUploadError(error.response?.data?.detail || "Could not remove uploaded media.");
    }
  };
  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(manualText);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      console.error("Failed to copy text:", err);
    }
  };

  return (
    <main className="flex-1 bg-slate-950 p-6 overflow-y-auto flex flex-col items-center">
      <div className="w-full max-w-xl">
        {/* Top Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <span className={`rounded-full px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide ${draft.category === "ai_jobs" ? "bg-amber-500/15 text-amber-300" : draft.category === "tech_meme" ? "bg-purple-500/15 text-purple-300" : draft.category === "ai_scam" ? "bg-red-500/15 text-red-300" : "bg-blue-500/15 text-blue-300"}`}>
            {CATEGORY_LABELS[draft.category] || draft.category?.replaceAll("_", " ") || "Post"}
          </span>
          <span className="text-xs text-slate-400">
            Thread ID:{" "}
            <code className="text-slate-200 bg-slate-900 px-1.5 py-0.5 rounded border border-slate-800">
              {draft.thread_id}
            </code>
          </span>

          <div className="flex items-center gap-2">
            {hasBoldMarkers && (
              <button
                type="button"
                onClick={() => setManualText(manualText.replace(/\*\*/g, ""))}
                title="Remove Markdown bold markers from the post"
                className="flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg bg-slate-800/80 text-amber-400 hover:bg-slate-800 transition cursor-pointer"
              >
                Remove bold markers
              </button>
            )}
            {isModified && (
              <button
                type="button"
                onClick={() => setManualText(draft.draft_text || "")}
                title="Revert to original generated text"
                className="flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg bg-slate-800/80 text-amber-400 hover:bg-slate-800 transition cursor-pointer"
              >
                <RotateCcw size={13} />
                Reset
              </button>
            )}

            <button
              type="button"
              onClick={handleCopy}
              className="flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg bg-slate-800 text-slate-300 hover:bg-slate-700 transition cursor-pointer"
            >
              {copied ? <Check size={13} className="text-emerald-400" /> : <Copy size={13} />}
              {copied ? "Copied" : "Copy"}
            </button>

            <button
              type="button"
              onClick={() => setIsEditingManual((prev) => !prev)}
              className={`flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg font-medium transition cursor-pointer ${
                isEditingManual
                  ? "bg-blue-600 text-white hover:bg-blue-500"
                  : "bg-slate-800 text-slate-200 hover:bg-slate-700"
              }`}
            >
              <Edit3 size={13} />
              {isEditingManual ? "Done Editing" : "Manual Text Tweak"}
            </button>
          </div>
        </div>

        <div className="w-full mb-3 rounded-lg border border-slate-700 bg-slate-900 p-3 text-sm text-slate-200">
          <div className="flex flex-wrap items-center gap-3">
            <label className="cursor-pointer rounded-md bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-500">
              {uploadingMedia ? "Uploading..." : "Upload image or MP4 video"}
              <input type="file" accept="image/jpeg,image/png,image/gif,video/mp4,.jpg,.jpeg,.png,.gif,.mp4" onChange={handleMediaUpload} disabled={uploadingMedia} className="hidden" />
            </label>
            {uploadedMedia?.media_url && (
              <button type="button" onClick={handleRemoveUploadedMedia} className="rounded-md bg-slate-800 px-3 py-2 text-xs hover:bg-slate-700">Use generated image instead</button>
            )}
            {mediaUrl && (
              <label className="flex items-center gap-2 text-xs">
                <input type="checkbox" checked={includeImage} onChange={(event) => setIncludeImage?.(event.target.checked)} className="h-4 w-4 accent-emerald-500" />
                Publish selected media
              </label>
            )}
          </div>
          <p className="mt-2 text-[11px] text-slate-400">Images: JPG, PNG, GIF. Video: MP4, up to 200 MB.</p>
          {uploadError && <p role="alert" className="mt-2 text-xs text-red-400">{uploadError}</p>}
        </div>
        {/* LinkedIn Post Card Mockup */}
        <article className="bg-white text-slate-900 rounded-xl shadow-xl border border-slate-200 overflow-hidden">
          {/* Author Header */}
          <div className="p-4 flex items-center gap-3">
            <div className="w-12 h-12 rounded-full bg-gradient-to-tr from-blue-600 to-indigo-600 text-white font-bold flex items-center justify-center text-lg shrink-0">
              AI
            </div>
            <div>
              <h3 className="font-semibold text-sm text-slate-900 leading-tight">
                Ashwini Kumar Maurya
              </h3>
              <p className="text-xs text-slate-500">
                AI Engineering &amp; Agentic Workflows • HCLTech
              </p>
              <p className="text-[11px] text-slate-400 flex items-center gap-1 mt-0.5">
                Now • <Globe size={11} />
              </p>
            </div>
          </div>

          {/* Post Body */}
          <div className="px-4 pb-3">
            {isEditingManual ? (
              <div>
                <textarea
                  rows={10}
                  value={manualText}
                  onChange={(e) => setManualText(e.target.value)}
                  placeholder="Write your LinkedIn post..."
                  className="w-full p-2.5 border border-blue-400 rounded-lg text-sm leading-relaxed focus:outline-none focus:ring-2 focus:ring-blue-500/30"
                />
                <div className="flex justify-end mt-1">
                  <span
                    className={`text-[11px] font-mono ${
                      isOverLimit ? "text-red-600 font-semibold" : "text-slate-400"
                    }`}
                  >
                    {charCount.toLocaleString()} / {LINKEDIN_MAX_CHARS.toLocaleString()} chars
                  </span>
                </div>
              </div>
            ) : (
              <div className="text-sm whitespace-pre-wrap leading-relaxed text-slate-800">
                {manualText}
              </div>
            )}

            {draft.category === "ai_jobs" && draft.source_url && (
              <a
                href={draft.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-3 inline-block text-sm font-medium text-blue-700 underline break-all"
              >
                Job details &amp; source credit
              </a>
            )}

            <section aria-label="Edit post hashtags" className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
              <h4 className="mb-2 flex items-center gap-1 text-xs font-semibold text-slate-700"><Hash size={13} /> Hashtags</h4>
              <div className="flex flex-wrap gap-1.5">
                {hashtags.length ? hashtags.map((tag) => (
                  <span key={tag} className="inline-flex items-center gap-1 rounded-full bg-blue-100 px-2.5 py-1 text-xs text-blue-800">
                    {tag}
                    <button type="button" onClick={() => removeHashtag(tag)} aria-label={`Remove ${tag}`} className="rounded-full hover:text-red-700"><X size={12} /></button>
                  </span>
                )) : <span className="text-xs text-slate-500">No hashtags yet.</span>}
              </div>
              <form onSubmit={(event) => { event.preventDefault(); addHashtag(hashtagInput); }} className="mt-2 flex gap-2">
                <input value={hashtagInput} onChange={(event) => setHashtagInput(event.target.value)} maxLength={50} aria-label="Add a hashtag" placeholder="Add a hashtag, e.g. AI or #Crypto" className="min-w-0 flex-1 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-blue-500 focus:outline-none" />
                <button type="submit" disabled={!hashtagInput.trim()} className="inline-flex items-center gap-1 rounded-md bg-blue-600 px-2.5 py-1.5 text-xs font-medium text-white disabled:opacity-50"><Plus size={13} /> Add</button>
              </form>
              {hashtagSuggestions.length > 0 && <div className="mt-2">
                <p className="mb-1 text-[10px] font-medium uppercase tracking-wide text-slate-500">Suggestions based on this post</p>
                <div className="flex flex-wrap gap-1.5">{hashtagSuggestions.map((tag) => <button key={tag} type="button" onClick={() => addHashtag(tag)} className="rounded-full border border-blue-200 px-2.5 py-1 text-[11px] text-blue-700 hover:bg-blue-100">{tag}</button>)}</div>
              </div>}
            </section>

            {/* Mobile Hook Fold Preview */}
            <div className="mt-3 p-2.5 bg-amber-50 border border-amber-200/80 rounded-lg text-[11px] text-amber-900 leading-normal">
              <strong className="font-semibold">
                👀 Mobile Hook Fold Preview (First {HOOK_FOLD_LIMIT} chars):
              </strong>{" "}
              "{hookPreview}
              {isTruncated ? "…" : ""}"
            </div>
          </div>

          {/* Generated Meme Image Preview */}
          {previewUrl && (
            <div className="border-t border-b border-slate-100 bg-slate-50 flex justify-center">
              {mediaType === "video" ? (
                <video src={previewUrl} controls className="max-h-[420px] w-full" />
              ) : (
                <img src={previewUrl} alt="Post media preview" loading="lazy" className="max-h-[420px] w-full object-contain" />
              )}
            </div>
          )}

          {/* LinkedIn Engagement Bar */}
          <div className="px-4 py-2.5 flex items-center justify-around text-slate-600 text-xs font-medium border-t border-slate-100 select-none">
            <span className="flex items-center gap-1.5">
              <ThumbsUp size={15} /> Like
            </span>
            <span className="flex items-center gap-1.5">
              <MessageSquare size={15} /> Comment
            </span>
            <span className="flex items-center gap-1.5">
              <Repeat size={15} /> Repost
            </span>
            <span className="flex items-center gap-1.5">
              <Send size={15} /> Send
            </span>
          </div>
        </article>
      </div>
    </main>
  );
}
