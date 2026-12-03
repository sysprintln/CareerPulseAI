import React, { useMemo } from "react";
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
  isGenerating = false,
  redisLatency = 1.2,
}) {
  const filteredDrafts = useMemo(() => {
    if (selectedCategory === "all") return drafts;
    return drafts.filter((d) => d.category === selectedCategory);
  }, [drafts, selectedCategory]);

  const targetCategory =
    selectedCategory === "all" ? "ai_news" : selectedCategory;
  const targetCategoryLabel = CATEGORY_LABELS[targetCategory] || "AI News";

  return (
    <aside className="w-80 bg-slate-900 text-slate-100 flex flex-col border-r border-slate-800 h-screen select-none">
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
                className={`text-[10px] px-1.5 py-0.2 rounded-full ${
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

      {/* Generate New Draft Trigger */}
      <div className="p-3 border-b border-slate-800">
        <button
          type="button"
          disabled={isGenerating}
          onClick={() => onTriggerNew(targetCategory)}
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
            const badgeLabel =
              CATEGORY_LABELS[item.category] || item.category;

            return (
              <button
                key={item.thread_id}
                type="button"
                onClick={() => setActiveDraft(item)}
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
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}