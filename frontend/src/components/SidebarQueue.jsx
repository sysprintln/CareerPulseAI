import React, { useMemo, useState } from "react";
import axios from "axios";
import { API_BASE } from "../api";
import {
  Newspaper,
  Briefcase,
  ShieldAlert,
  Laugh,
  PlusCircle,
  Zap,
  Loader2,
} from "lucide-react";

const CATEGORIES = [
  { id: "all", label: "All Drafts", icon: Zap },
  { id: "ai_news", label: "AI News", icon: Newspaper },
  { id: "ai_jobs", label: "AI Jobs", icon: Briefcase },
  { id: "ai_scam", label: "Scam Alerts", icon: ShieldAlert },
  { id: "tech_meme", label: "Tech Memes", icon: Laugh },
];

const CATEGORY_LABELS = Object.fromEntries(
  CATEGORIES.map((cat) => [cat.id, cat.label])
);

export default function SidebarQueue({
  drafts = [],
  selectedCategory = "all",
  setSelectedCategory,
  activeDraft,
  setActiveDraft,
  onTriggerNew,
  onFeedback,
  fetchPending,
  isGenerating = false,
  redisLatency = 1.2,
}) {
  // Category Muting State
  const [mutedCategories, setMutedCategories] = useState(() => new Set());
  const [topic, setTopic] = useState("");

  // Delete Modal State
  const [deleteModal, setDeleteModal] = useState({
    show: false,
    threadId: null,
    processing: false,
    success: false,
    error: false,
    message: "",
  });

  const isCategoryMuted = (category) => mutedCategories.has(category);

  const toggleCategoryMute = (category) => {
    setMutedCategories((prev) => {
      const next = new Set(prev);
      if (next.has(category)) next.delete(category);
      else next.add(category);
      return next;
    });
  };

  const filteredDrafts = useMemo(() => {
    if (selectedCategory === "all") {
      return drafts.filter((d) => !mutedCategories.has(d.category));
    }
    return drafts.filter(
      (d) => d.category === selectedCategory && !mutedCategories.has(d.category)
    );
  }, [drafts, selectedCategory, mutedCategories]);

  const targetCategory =
    selectedCategory === "all" ? "ai_news" : selectedCategory;
  const targetCategoryLabel = CATEGORY_LABELS[targetCategory] || "AI News";

  const showDeleteConfirm = (threadId) => {
    setDeleteModal({
      show: true,
      threadId,
      processing: false,
      success: false,
      error: false,
      message: "",
    });
  };

  const closeDeleteModal = () => {
    setDeleteModal({
      show: false,
      threadId: null,
      processing: false,
      success: false,
      error: false,
      message: "",
    });
  };

  const handleDeleteAction = async () => {
    const { threadId } = deleteModal;
    if (!threadId) return;

    setDeleteModal((prev) => ({
      ...prev,
      show: true,
      processing: true,
      success: false,
      error: false,
      message: "",
    }));

    try {
      const res = await axios.delete(`${API_BASE}/api/workflows/${threadId}`);

      if (activeDraft?.thread_id === threadId && typeof setActiveDraft === "function") {
        setActiveDraft(null);
      }

      if (typeof onFeedback === "function") {
        onFeedback(`remove draft ${threadId}`);
      }

      setDeleteModal({
        show: true,
        threadId,
        processing: false,
        success: true,
        error: false,
        message: res.data?.message || "Draft removed successfully.",
      });

      if (typeof fetchPending === "function") {
        setTimeout(() => {
          fetchPending({ autoSelectFirst: true });
        }, 500);
      }
    } catch (error) {
      setDeleteModal({
        show: true,
        threadId,
        processing: false,
        success: false,
        error: true,
        message: error.response?.data?.detail || "Failed to delete draft.",
      });
      console.error("Delete error:", error);
    }
  };

  const isFinishedState = deleteModal.success || deleteModal.error;

  return (
    <aside className="draft-queue w-80 bg-slate-900 text-slate-100 flex flex-col border-r border-slate-800 h-screen select-none">
      {/* Header */}
      <div className="p-4 border-b border-slate-800 flex items-center justify-between">
        <div>
          <h1 className="font-bold text-lg text-white flex items-center gap-1.5">
            <span>🚀</span> AI Influencer HQ
          </h1>
          <p className="text-xs text-emerald-400 mt-0.5 font-mono">
            ⚡ Redis Cache: {redisLatency} ms
          </p>
        </div>
      </div>

      {/* Category Filter Tabs */}
      <div className="p-3 grid grid-cols-2 gap-1.5 border-b border-slate-800">
        {CATEGORIES.map(({ id, label, icon: Icon }) => {
          const isActive = selectedCategory === id;
          const count =
            id === "all"
              ? drafts.length
              : drafts.filter((d) => d.category === id).length;

          return (
            <button
              key={id}
              type="button"
              aria-pressed={isActive}
              onClick={() => setSelectedCategory(id)}
              className={`flex items-center justify-between px-2.5 py-2 rounded-lg text-xs font-medium transition cursor-pointer ${
                isActive
                  ? "bg-blue-600 text-white shadow-sm"
                  : "bg-slate-800/70 text-slate-300 hover:bg-slate-800 hover:text-white"
              }`}
            >
              <span className="flex items-center gap-1.5 truncate">
                <Icon size={14} className="shrink-0" />
                <span className="truncate">{label}</span>
              </span>
              <span
                className={`text-[10px] px-1.5 py-0.5 rounded-full ${
                  isActive
                    ? "bg-blue-500 text-white"
                    : "bg-slate-700/80 text-slate-400"
                }`}
              >
                {count}
              </span>
            </button>
          );
        })}
      </div>

      {/* Topic focus for user-requested source search */}
      <div className="border-b border-slate-800 p-3">
        <label htmlFor="draft-topic" className="mb-1.5 block text-[11px] font-medium text-slate-400">Optional topic focus</label>
        <input
          id="draft-topic"
          value={topic}
          onChange={(event) => setTopic(event.target.value)}
          maxLength={160}
          placeholder="e.g. crypto, Bitcoin, AI agents"
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
        />
      </div>

      {/* Generate New Draft Trigger */}
      <div className="p-3 border-b border-slate-800">
        <button
          type="button"
          disabled={isGenerating}
          onClick={() => onTriggerNew(targetCategory, topic)}
          className="w-full py-2.5 px-3 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 disabled:cursor-not-allowed text-white rounded-lg text-xs font-semibold flex items-center justify-center gap-2 transition cursor-pointer shadow-sm"
        >
          {isGenerating ? (
            <>
              <Loader2 size={16} className="animate-spin" />
              <span>Generating via LangGraph...</span>
            </>
          ) : (
            <>
              <PlusCircle size={16} />
              <span>New {targetCategoryLabel} Draft</span>
            </>
          )}
        </button>
      </div>

      {/* Pending Review Queue List */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        {filteredDrafts.length === 0 ? (
          <div className="text-center py-10 px-4">
            <p className="text-xs text-slate-400">
              No pending drafts in{" "}
              <span className="text-slate-300 font-medium">
                {CATEGORY_LABELS[selectedCategory]}
              </span>
              .
            </p>
            <p className="text-[11px] text-slate-500 mt-1">
              Click the button above to generate one!
            </p>
          </div>
        ) : (
          filteredDrafts.map((item) => {
            const isSelected = activeDraft?.thread_id === item.thread_id;
            const badgeLabel = CATEGORY_LABELS[item.category] || item.category;

            return (
              <div
                key={item.thread_id}
                role="button"
                tabIndex={0}
                onClick={() => setActiveDraft(item)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setActiveDraft(item);
                  }
                }}
                className={`w-full text-left p-3 rounded-xl border cursor-pointer transition ${
                  isSelected
                    ? "bg-slate-800 border-blue-500 ring-1 ring-blue-500/30"
                    : "bg-slate-800/40 border-slate-800 hover:border-slate-700 hover:bg-slate-800/60"
                }`}
              >
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded bg-blue-500/20 text-blue-300 font-semibold">
                    {badgeLabel}
                  </span>
                  <span className="text-[10px] text-slate-400 font-mono">
                    Rev #{item.revision_count ?? 0}
                  </span>
                </div>
                <p className="text-xs text-slate-200 line-clamp-2 font-medium leading-relaxed">
                  {item.draft_text || "Untitled draft..."}
                </p>

                {/* Category Mute/Unmute Feature */}
                <div
                  className="mt-2 text-xs text-slate-500"
                  onClick={(e) => e.stopPropagation()}
                >
                  <button
                    type="button"
                    onClick={() => toggleCategoryMute(item.category)}
                    className={`cursor-pointer transition ${
                      isCategoryMuted(item.category)
                        ? "text-emerald-400"
                        : "text-slate-400"
                    }`}
                    title={
                      isCategoryMuted(item.category)
                        ? "Unmute this category"
                        : "Mute this category"
                    }
                  >
                    {isCategoryMuted(item.category) ? "🙈" : "📢"}
                  </button>{" "}
                  {CATEGORY_LABELS[item.category]}
                </div>

                {/* Delete Post Button with Custom Popups */}
                <div
                  className="mt-2"
                  onClick={(e) => e.stopPropagation()}
                >
                  <button
                    type="button"
                    onClick={() => showDeleteConfirm(item.thread_id)}
                    className="w-full py-2 px-3 text-xs font-medium text-white bg-red-600 rounded-lg hover:bg-red-700 transition cursor-pointer focus:outline-none focus:ring-2 focus:ring-red-500 focus:ring-offset-2 focus:ring-offset-slate-900"
                  >
                    <svg
                      className="inline-block mr-1.5 align-middle w-3.5 h-3.5"
                      viewBox="0 0 24 24"
                      strokeWidth="1.5"
                      stroke="currentColor"
                      fill="none"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <path d="M3 6h18" />
                      <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" />
                      <path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
                      <line x1="10" y1="11" x2="10" y2="17" />
                      <line x1="14" y1="11" x2="14" y2="17" />
                    </svg>
                    Delete from Queue
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Delete Confirmation Modal */}
      {deleteModal.show && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-slate-900 rounded-lg p-6 w-full max-w-md mx-4 border border-slate-800 shadow-xl">
            <h3 className="text-xl font-bold text-white mb-3">
              {deleteModal.processing
                ? "Deleting..."
                : deleteModal.success
                ? "Success!"
                : deleteModal.error
                ? "Error"
                : "Confirm Delete"}
            </h3>

            {deleteModal.processing && (
              <p className="text-sm text-slate-400 mb-4">
                Please wait while the system removes the draft from the queue and
                database.
              </p>
            )}

            {!deleteModal.processing && !isFinishedState && (
              <p className="text-sm text-slate-400 mb-4">
                Are you sure you want to remove this draft from the queue?
              </p>
            )}

            {deleteModal.error && (
              <p className="text-sm text-red-400 mb-4">{deleteModal.message}</p>
            )}

            {deleteModal.success && (
              <p className="text-sm text-emerald-400 mb-4">
                {deleteModal.message}
              </p>
            )}

            <div className="flex gap-3 pt-2">
              {isFinishedState ? (
                <button
                  type="button"
                  onClick={closeDeleteModal}
                  className="flex-1 py-2 px-4 text-sm font-medium text-white bg-slate-700 rounded-lg hover:bg-slate-600 transition cursor-pointer"
                >
                  Close
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={closeDeleteModal}
                    disabled={deleteModal.processing}
                    className="flex-1 py-2 px-4 text-sm font-medium text-slate-300 bg-slate-800 rounded-lg hover:bg-slate-700 disabled:opacity-50 transition cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={handleDeleteAction}
                    disabled={deleteModal.processing}
                    className="flex-1 py-2 px-4 text-sm font-medium text-white bg-red-600 rounded-lg hover:bg-red-700 disabled:opacity-50 transition cursor-pointer"
                  >
                    {deleteModal.processing ? "Deleting..." : "Delete"}
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </aside>
  );
}