import React, { useState, useEffect } from "react";
import {
  Sparkles,
  CheckCircle2,
  SendHorizontal,
  Loader2,
  CornerDownLeft,
} from "lucide-react";

const QUICK_CHIPS = [
  "Make the opening hook punchier and shorter",
  "Keep the post, but make the meme captions funnier",
  "Add 3 actionable takeaways for software engineers",
  "Make the tone more conversational and less formal",
];

export default function FeedbackChat({
  draft,
  onSendFeedback,
  onApprove,
  publishLinkedIn = true,
  setPublishLinkedIn,
  publishReddit = false,
  setPublishReddit,
  redditConfigured = false,
  includeImage = true,
  setIncludeImage,
  hasImage = false,
  isBusy = false,
}) {
  const [feedback, setFeedback] = useState("");
  const [activeAction, setActiveAction] = useState(null); // "revising" | "publishing" | null

  // Reset input and active action state when switching drafts or finishing work
  useEffect(() => {
    setFeedback("");
    setActiveAction(null);
  }, [draft?.thread_id]);

  useEffect(() => {
    if (!isBusy) {
      setActiveAction(null);
    }
  }, [isBusy]);

  if (!draft) return null;

  const triggerFeedback = (promptText) => {
    const trimmed = promptText.trim();
    if (!trimmed || isBusy) return;
    setActiveAction("revising");
    onSendFeedback(trimmed);
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    triggerFeedback(feedback);
    setFeedback("");
  };

  const handleKeyDown = (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      handleSubmit(e);
    }
  };

  const handleApproveClick = () => {
    if (isBusy) return;
    setActiveAction("publishing");
    onApprove();
  };

  return (
    <aside className="feedback-panel w-96 bg-slate-900 border-l border-slate-800 p-4 flex flex-col justify-between h-screen text-slate-100 select-none">
      {/* Scrollable Upper Section */}
      <div className="overflow-y-auto pr-1 space-y-5">
        {/* Header */}
        <div>
          <div className="flex items-center justify-between mb-1">
            <h2 className="font-bold text-sm flex items-center gap-2 text-white">
              <Sparkles size={16} className="text-amber-400 shrink-0" />
              LangGraph HITL Revision Loop
            </h2>
            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30">
              Rev #{draft.revision_count ?? 0}
            </span>
          </div>
          <p className="text-xs text-slate-400 leading-relaxed">
            Execution is paused at{" "}
            <code className="text-slate-200 bg-slate-950 px-1.5 py-0.5 rounded border border-slate-800">
              human_review_node
            </code>
            . Ask the agent to refine the text or meme!
          </p>
        </div>

        {/* Quick Revision Chips */}
        <div className="space-y-2">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            1-Click Revision Prompts
          </p>
          <div className="space-y-1.5">
            {QUICK_CHIPS.map((chip) => (
              <button
                key={chip}
                type="button"
                disabled={isBusy}
                onClick={() => triggerFeedback(chip)}
                className="w-full text-left text-xs p-2.5 rounded-lg bg-slate-800/80 hover:bg-slate-700/90 border border-slate-700/50 text-slate-200 transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              >
                “{chip}”
              </button>
            ))}
          </div>
        </div>

        {/* Custom Revision Input */}
        <form onSubmit={handleSubmit} className="space-y-2.5">
          <div className="flex items-center justify-between">
            <label
              htmlFor="hitl-feedback-input"
              className="text-[11px] font-semibold uppercase tracking-wider text-slate-400"
            >
              Custom Instruction
            </label>
            <span className="text-[10px] text-slate-500 flex items-center gap-1">
              <CornerDownLeft size={10} /> Ctrl/⌘ + Enter
            </span>
          </div>

          <textarea
            id="hitl-feedback-input"
            rows={4}
            disabled={isBusy}
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="e.g., Change top meme text to 'Junior Devs' and make the hook more urgent..."
            className="w-full p-3 rounded-xl bg-slate-950 border border-slate-700 text-xs text-white placeholder:text-slate-500 leading-relaxed focus:border-blue-500 focus:ring-1 focus:ring-blue-500/40 focus:outline-none disabled:opacity-50 select-text"
          />

          <button
            type="submit"
            disabled={isBusy || !feedback.trim()}
            className="w-full py-2.5 px-3 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-xl text-xs font-semibold flex items-center justify-center gap-2 cursor-pointer transition shadow-sm"
          >
            {isBusy && activeAction === "revising" ? (
              <>
                <Loader2 size={15} className="animate-spin" />
                <span>Agent Revising...</span>
              </>
            ) : (
              <>
                <SendHorizontal size={15} />
                <span>Send Feedback &amp; Re-Draft</span>
              </>
            )}
          </button>
        </form>
      </div>

      {/* Choose publishing destinations */}
      <div className="pt-4 mt-4 border-t border-slate-800 space-y-3">
        <p className="text-xs font-semibold text-slate-300">Publish to</p>
        <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
          <input type="checkbox" checked={publishLinkedIn} onChange={(event) => setPublishLinkedIn?.(event.target.checked)} disabled={isBusy} className="h-4 w-4 accent-blue-500" />
          LinkedIn
        </label>
        <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
          <input type="checkbox" checked={publishReddit} onChange={(event) => setPublishReddit?.(event.target.checked)} disabled={isBusy} className="h-4 w-4 accent-orange-500" />
          Reddit
        </label>
        {publishReddit && !redditConfigured && (
          <p className="text-xs text-amber-400">Configure Reddit OAuth credentials and subreddit in backend .env before publishing.</p>
        )}
        {hasImage && (
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input type="checkbox" checked={includeImage} onChange={(event) => setIncludeImage?.(event.target.checked)} disabled={isBusy} className="h-4 w-4 accent-emerald-500" />
            Include generated image in post
          </label>
        )}
        <button
          type="button"
          disabled={isBusy}
          onClick={handleApproveClick}
          className="w-full py-3 px-4 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 disabled:cursor-not-allowed text-white rounded-xl font-bold text-sm flex items-center justify-center gap-2 shadow-lg cursor-pointer transition"
        >
          {isBusy && activeAction === "publishing" ? (
            <>
              <Loader2 size={18} className="animate-spin" />
              <span>Publishing to selected platforms...</span>
            </>
          ) : (
            <>
              <CheckCircle2 size={18} />
              <span>Approve &amp; Publish</span>
            </>
          )}
        </button>
      </div>
    </aside>
  );
}
