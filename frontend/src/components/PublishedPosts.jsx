import React, { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { API_BASE } from "../api";
import { ExternalLink, ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";

const CATEGORY_LABELS = {
  ai_news: "AI News",
  ai_jobs: "AI Jobs",
  ai_scam: "Scam Alert",
  tech_meme: "Tech Meme",
};

const FILTERS = [
  { id: "all", label: "All platforms" },
  { id: "linkedin", label: "LinkedIn" },
  { id: "reddit", label: "Reddit" },
];

function formatDate(value) {
  if (!value) return "Date unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Date unavailable" : date.toLocaleString();
}

export default function PublishedPosts() {
  const [platform, setPlatform] = useState("all");
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ items: [], total: 0, pages: 0 });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const loadPosts = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await axios.get(`${API_BASE}/api/posts/published`, {
        params: { platform, page, page_size: 10 },
        withCredentials: true,
      });
      setData(response.data);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load published posts.");
    } finally {
      setLoading(false);
    }
  }, [page, platform]);

  useEffect(() => {
    loadPosts();
  }, [loadPosts]);

  const changeFilter = (value) => {
    setPlatform(value);
    setPage(1);
  };

  return (
    <main className="flex-1 min-w-0 h-screen overflow-y-auto bg-slate-950 p-6 text-slate-100">
      <div className="mx-auto max-w-4xl">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold text-white">Published posts</h1>
            <p className="mt-1 text-xs text-slate-400">Newest posts appear first · {data.total} total</p>
          </div>
          <button type="button" onClick={loadPosts} disabled={loading} className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800 disabled:opacity-50">
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} /> Refresh
          </button>
        </div>

        <div className="mb-5 flex gap-2">
          {FILTERS.map((filter) => (
            <button key={filter.id} type="button" onClick={() => changeFilter(filter.id)} aria-pressed={platform === filter.id} className={`rounded-lg px-3 py-2 text-xs font-medium ${platform === filter.id ? "bg-blue-600 text-white" : "bg-slate-900 text-slate-300 hover:bg-slate-800"}`}>
              {filter.label}
            </button>
          ))}
        </div>

        {error && <div role="alert" className="mb-4 rounded-lg border border-red-800 bg-red-950/50 p-3 text-sm text-red-300">{error}</div>}
        {loading && <p className="py-10 text-center text-sm text-slate-400">Loading published posts…</p>}
        {!loading && !error && data.items.length === 0 && <p className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">No published posts found for this filter.</p>}

        <div className="space-y-3">
          {data.items.map((post) => (
            <article key={post.thread_id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  {post.platforms.map((target) => (
                    <span key={target} className={`rounded-full px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide ${target === "reddit" ? "bg-orange-500/15 text-orange-300" : "bg-blue-500/15 text-blue-300"}`}>
                      {target}
                    </span>
                  ))}
                  <span className={`rounded-full px-2.5 py-1 text-[10px] font-semibold ${post.category === "ai_jobs" ? "bg-amber-500/15 text-amber-300" : post.category === "tech_meme" ? "bg-purple-500/15 text-purple-300" : post.category === "ai_scam" ? "bg-red-500/15 text-red-300" : "bg-blue-500/15 text-blue-300"}`}>{CATEGORY_LABELS[post.category] || post.category?.replaceAll("_", " ") || "Post"}</span>
                </div>
                <time className="text-xs text-slate-400">{formatDate(post.published_at)}</time>
              </div>
              <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-200">{post.draft_text}</p>
              <div className="mt-4 flex flex-wrap gap-3">
                {post.linkedin_urn && (
                  <a href={`https://www.linkedin.com/feed/update/${encodeURIComponent(post.linkedin_urn)}/`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-blue-300 hover:text-blue-200">Open LinkedIn <ExternalLink size={12} /></a>
                )}
                {post.reddit_url && (
                  <a href={post.reddit_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-orange-300 hover:text-orange-200">Open Reddit <ExternalLink size={12} /></a>
                )}
                {post.source_url && (
                  <a href={post.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-300">Source <ExternalLink size={12} /></a>
                )}
              </div>
            </article>
          ))}
        </div>

        <div className="mt-6 flex items-center justify-between border-t border-slate-800 pt-4">
          <span className="text-xs text-slate-400">Page {data.page || page} of {Math.max(data.pages || 0, 1)}</span>
          <div className="flex gap-2">
            <button type="button" onClick={() => setPage((current) => Math.max(1, current - 1))} disabled={page <= 1 || loading} className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-3 py-2 text-xs text-slate-200 disabled:opacity-40"><ChevronLeft size={14} /> Previous</button>
            <button type="button" onClick={() => setPage((current) => current + 1)} disabled={page >= (data.pages || 0) || loading} className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-3 py-2 text-xs text-slate-200 disabled:opacity-40">Next <ChevronRight size={14} /></button>
          </div>
        </div>
      </div>
    </main>
  );
}
