import React, { useState, useEffect } from "react";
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
} from "lucide-react";

const API_BASE =
  (typeof import.meta !== "undefined" && import.meta.env?.VITE_API_BASE) ||
  (typeof process !== "undefined" && process.env?.REACT_APP_API_BASE) ||
  "http://localhost:8000";

const HOOK_FOLD_LIMIT = 210;
const LINKEDIN_MAX_CHARS = 3000;

export default function LinkedInPreview({ draft, manualText = "", setManualText }) {
  const [isEditingManual, setIsEditingManual] = useState(false);
  const [copied, setCopied] = useState(false);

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
  const hasBoldMarkers = manualText.includes("**");
  const isTruncated = manualText.length > HOOK_FOLD_LIMIT;
  const hookPreview = manualText.slice(0, HOOK_FOLD_LIMIT);
  const charCount = manualText.length;
  const isOverLimit = charCount > LINKEDIN_MAX_CHARS;

  const shouldShowImage = draft.meme_web_url;
  const imageUrl = shouldShowImage
    ? `${draft.meme_web_url.startsWith("http") ? "" : API_BASE}${draft.meme_web_url}?t=${draft.revision_count ?? 0}`
    : null;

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
          {imageUrl && (
            <div className="border-t border-b border-slate-100 bg-slate-50 flex justify-center">
              <img
                src={imageUrl}
                alt="Generated Tech Meme"
                loading="lazy"
                className="max-h-[420px] w-full object-contain"
              />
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
