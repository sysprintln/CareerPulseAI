import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { ExternalLink, RefreshCw, Sparkles } from "lucide-react";
import { API_BASE } from "../api";

const TOPICS = [
  "Bitcoin and crypto",
  "Ethereum",
  "AI agents",
  "Nvidia chips",
  "OpenAI",
  "Anthropic Claude",
  "Apple technology",
  "Cybersecurity",
  "Robotics",
  "Startups and venture capital",
];

const TECH_HASHTAGS = [
  { tag: "#AI", use: "AI news and tools" },
  { tag: "#AIAgents", use: "AI agent updates and memes" },
  { tag: "#OpenAI", use: "AI product news" },
  { tag: "#ClaudeAI", use: "Anthropic and Claude updates" },
  { tag: "#Bitcoin", use: "Crypto news and scams" },
  { tag: "#Ethereum", use: "Web3 and crypto stories" },
  { tag: "#Cybersecurity", use: "Security alerts and scam awareness" },
  { tag: "#TechJobs", use: "Technology jobs and hiring" },
  { tag: "#Hiring", use: "Job openings and recruitment" },
  { tag: "#TechMeme", use: "Technology memes and humor" },
];

export default function TrendingPosts({ onGenerate, isGenerating = false }) {
  const [topic, setTopic] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [showMoreTopics, setShowMoreTopics] = useState(false);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const loadTrending = useCallback(async (searchTopic = "") => {
    setLoading(true);
    setError("");
    try {
      const { data } = await axios.get(`${API_BASE}/api/trending`, {
        params: { topic: searchTopic.trim(), limit: 20 },
      });
      setItems(data.items || []);
      setActiveSearch(searchTopic.trim());
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Could not load trending stories.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => loadTrending(""), 0);
    return () => window.clearTimeout(timer);
  }, [loadTrending]);

  const submitSearch = (event) => {
    event.preventDefault();
    loadTrending(topic);
  };

  const chooseTopic = (value) => {
    setTopic(value);
    loadTrending(value);
  };

  return (
    <main className="flex h-screen flex-1 min-w-0 overflow-y-auto bg-slate-950 text-slate-100">
      <aside className="w-60 shrink-0 border-r border-slate-800 bg-slate-900/70 p-4">
        <h2 className="mb-1 text-sm font-semibold text-white">Top tech topics</h2>
        <p className="mb-4 text-[11px] text-slate-500">Choose one to find related stories.</p>
        <ol className="space-y-1.5">
          {TOPICS.slice(0, showMoreTopics ? 10 : 5).map((item, index) => (
            <li key={item}>
              <button type="button" onClick={() => chooseTopic(item)} className={`w-full rounded-lg px-2.5 py-2 text-left text-xs transition ${activeSearch === item ? "bg-blue-600/20 text-blue-200" : "text-slate-300 hover:bg-slate-800 hover:text-white"}`}>
                <span className="mr-2 text-slate-500">{String(index + 1).padStart(2, "0")}</span>{item}
              </button>
            </li>
          ))}
        </ol>
        <button type="button" onClick={() => setShowMoreTopics((visible) => !visible)} className="mt-3 w-full rounded-lg border border-slate-700 px-3 py-2 text-xs font-medium text-blue-300 hover:bg-slate-800">
          {showMoreTopics ? "Show fewer topics" : "Show more topics"}
        </button>

        <div className="mt-6 border-t border-slate-800 pt-4">
          <h2 className="mb-1 text-sm font-semibold text-white">Top hashtags</h2>
          <p className="mb-3 text-[11px] leading-relaxed text-slate-500">10 topic-fit suggestions for posts, memes, jobs, and scam awareness. Check live interest on X or Google Trends; these are not live popularity rankings.</p>
          <ul className="space-y-2">
            {TECH_HASHTAGS.map(({ tag, use }) => {
              const searchTerm = encodeURIComponent(tag);
              return (
                <li key={tag} className="rounded-lg border border-slate-800 bg-slate-950/60 p-2">
                  <button type="button" onClick={() => { setTopic(tag.slice(1)); loadTrending(tag.slice(1)); }} className="text-left text-xs font-medium text-cyan-300 hover:text-cyan-200">
                    {tag}
                  </button>
                  <p className="mt-0.5 text-[10px] text-slate-500">{use}</p>
                  <div className="mt-1.5 flex gap-3 text-[10px]">
                    <a href={`https://x.com/search?q=${searchTerm}&src=typed_query&f=live`} target="_blank" rel="noreferrer" className="text-blue-300 hover:text-blue-200">Check X</a>
                    <a href={`https://trends.google.com/trends/explore?date=now%207-d&q=${searchTerm}`} target="_blank" rel="noreferrer" className="text-blue-300 hover:text-blue-200">Google Trends</a>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      </aside>

      <section className="min-w-0 flex-1 overflow-y-auto p-6">
        <div className="mx-auto max-w-4xl">
          <div className="mb-6 flex items-start justify-between gap-3">
            <div>
              <h1 className="text-xl font-bold text-white">Trending tech topics</h1>
              <p className="mt-1 text-xs text-slate-400">Blank search loads popular recent tech stories. Enter a topic to find related news.</p>
            </div>
            <button type="button" onClick={() => loadTrending(topic)} disabled={loading} aria-label="Refresh trending stories" className="rounded-lg border border-slate-700 bg-slate-900 p-2 text-slate-300 hover:bg-slate-800 disabled:opacity-50"><RefreshCw size={15} className={loading ? "animate-spin" : ""} /></button>
          </div>

          <form onSubmit={submitSearch} className="mb-5 flex gap-2">
            <input value={topic} onChange={(event) => setTopic(event.target.value)} maxLength={160} aria-label="Trending topic search" placeholder="Search crypto, AI agents, Nvidia… (blank for latest)" className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none" />
            <button type="submit" disabled={loading} className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50">Search</button>
          </form>

          {error && <p role="alert" className="mb-4 rounded-lg border border-red-800 bg-red-950/50 p-3 text-sm text-red-300">{error}</p>}
          {loading && <p className="py-8 text-center text-sm text-slate-400">Loading current stories…</p>}
          {!loading && !error && items.length === 0 && <p className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">No stories found. Try another topic.</p>}

          <div className="space-y-3">
            {items.map((item) => (
              <article key={item.url} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                <p className="mb-2 text-[10px] uppercase tracking-wide text-amber-300">{item.source} · {item.published_at || "Recent"}</p>
                <h2 className="text-sm font-semibold text-white">{item.title}</h2>
                {item.summary && <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-slate-400">{item.summary}</p>}
                <div className="mt-3 flex flex-wrap gap-4">
                  <a href={item.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-blue-300 hover:text-blue-200">Read story <ExternalLink size={12} /></a>
                  <button type="button" disabled={isGenerating} onClick={() => onGenerate?.("ai_news", item.title)} className="inline-flex items-center gap-1 text-xs text-emerald-300 hover:text-emerald-200 disabled:opacity-50">Generate AI news post <Sparkles size={12} /></button>
                  <button type="button" disabled={isGenerating} onClick={() => onGenerate?.("tech_meme", item.title)} className="inline-flex items-center gap-1 text-xs text-purple-300 hover:text-purple-200 disabled:opacity-50">Make meme <Sparkles size={12} /></button>
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>
    </main>
  );
}
