import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { ExternalLink, RefreshCw, Sparkles } from "lucide-react";
import { API_BASE } from "../api";
import {
  buildTopicUsage,
  filterFullyUsedTopics,
  isTopicCategoryUsed,
  markTopicCategoryUsed,
} from "./trendingTopics";

const STOP_WORDS = new Set([
  "about", "after", "also", "amid", "been", "being", "could", "from", "have",
  "into", "more", "most", "over", "says", "their", "there", "these", "they",
  "this", "those", "through", "under", "were", "what", "when", "where", "which",
  "while", "with", "would", "your", "latest", "report", "reports", "news", "update",
  "updates", "today", "new", "tech", "technology", "using", "make", "makes",
]);

function trendingTerms(items, phraseLength = 2, limit = 10) {
  const scores = new Map();
  for (const item of items) {
    const titleWords = (item.title || "").toLowerCase().match(/[a-z0-9]+/g) || [];
    const summaryWords = (item.summary || "").toLowerCase().match(/[a-z0-9]+/g) || [];
    for (const [words, weight] of [[titleWords, 3], [summaryWords, 1]]) {
      for (let i = 0; i <= words.length - phraseLength; i += 1) {
        const parts = words.slice(i, i + phraseLength);
        if (parts.some((word) => word.length < 3 || STOP_WORDS.has(word))) continue;
        const term = parts.join(" ");
        scores.set(term, (scores.get(term) || 0) + weight);
      }
    }
  }
  return [...scores.entries()]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, limit)
    .map(([term]) => term);
}

export default function TrendingPosts({ onGenerate, isGenerating = false }) {
  const [topic, setTopic] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [showMoreTopics, setShowMoreTopics] = useState(false);
  const [timeframe, setTimeframe] = useState("24h");
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [refreshingSection, setRefreshingSection] = useState("");
  const [topicUsage, setTopicUsage] = useState({});

  const loadTopicUsage = useCallback(async () => {
    try {
      const { data } = await axios.get(`${API_BASE}/api/trending/usage`);
      setTopicUsage(buildTopicUsage(data.items || []));
    } catch (requestError) {
      console.error("Could not load trending topic usage:", requestError);
    }
  }, []);

  const loadTrending = useCallback(async (searchTopic = "", refresh = false) => {
    setLoading(true);
    setError("");
    try {
      const { data } = await axios.get(`${API_BASE}/api/trending`, {
        params: { topic: searchTopic.trim(), limit: 30, timeframe, refresh },
      });
      setItems(data.items || []);
      setActiveSearch(searchTopic.trim());
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Could not load trending stories.");
    } finally {
      setLoading(false);
    }
  }, [timeframe]);

  const availableItems = filterFullyUsedTopics(items, topicUsage);
  const topics = trendingTerms(availableItems, 2, 10);
  const hashtags = trendingTerms(availableItems, 1, 10);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      loadTrending("");
      loadTopicUsage();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadTrending, loadTopicUsage]);

  const submitSearch = (event) => {
    event.preventDefault();
    loadTrending(topic);
  };

  const chooseTopic = (value) => {
    setTopic(value);
    loadTrending(value);
  };

  const refreshSection = async (section) => {
    setRefreshingSection(section);
    try {
      await loadTrending("", true);
      await loadTopicUsage();
    } finally {
      setRefreshingSection("");
    }
  };

  const createFromTopic = async (category, item) => {
    setTopicUsage((current) => markTopicCategoryUsed(current, item.url, category));
    try {
      await onGenerate?.(category, item.title);
    } finally {
      await loadTopicUsage();
    }
  };

  return (
    <main className="trending-layout flex h-screen flex-1 min-w-0 overflow-y-auto bg-slate-950 text-slate-100">
      <aside className="trending-sidebar w-60 shrink-0 border-r border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-1 flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-white">Top tech topics</h2>
          <button type="button" onClick={() => refreshSection("topics")} disabled={Boolean(refreshingSection)} aria-label="Refresh top tech topics" title="Refresh all top tech topics" className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-blue-300 disabled:opacity-50">
            <RefreshCw size={13} className={refreshingSection === "topics" ? "animate-spin" : ""} />
          </button>
        </div>
        <p className="mb-4 text-[11px] text-slate-500">Headline trends · {timeframe}</p>
        <ol className="space-y-1.5">
          {topics.slice(0, showMoreTopics ? 10 : 5).map((item, index) => (
            <li key={item}>
              <button type="button" onClick={() => chooseTopic(item)} className={`w-full rounded-lg px-2.5 py-2 text-left text-xs transition ${activeSearch === item ? "bg-blue-600/20 text-blue-200" : "text-slate-300 hover:bg-slate-800 hover:text-white"}`}>
                <span className="mr-2 text-slate-500">{String(index + 1).padStart(2, "0")}</span>{item}
              </button>
            </li>
          ))}
        </ol>
        {topics.length > 5 && <button type="button" onClick={() => setShowMoreTopics((visible) => !visible)} className="mt-3 w-full rounded-lg border border-slate-700 px-3 py-2 text-xs font-medium text-blue-300 hover:bg-slate-800">
          {showMoreTopics ? "Show fewer topics" : "Show more topics"}
        </button>}

        <div className="mt-6 border-t border-slate-800 pt-4">
          <div className="mb-1 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-white">Top hashtags</h2>
            <button type="button" onClick={() => refreshSection("hashtags")} disabled={Boolean(refreshingSection)} aria-label="Refresh top hashtags" title="Refresh all top hashtags" className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-blue-300 disabled:opacity-50">
              <RefreshCw size={13} className={refreshingSection === "hashtags" ? "animate-spin" : ""} />
            </button>
          </div>
          <p className="mb-3 text-[11px] leading-relaxed text-slate-500">Headline keywords · {timeframe}</p>
          <ul className="space-y-2">
            {hashtags.map((term) => {
              const tag = `#${term.replace(/\s+/g, "")}`;
              const searchTerm = encodeURIComponent(tag);
              return (
                <li key={tag} className="rounded-lg border border-slate-800 bg-slate-950/60 p-2">
                  <button type="button" onClick={() => { setTopic(term); loadTrending(term); }} className="text-left text-xs font-medium text-cyan-300 hover:text-cyan-200">
                    {tag}
                  </button>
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
              <p className="mt-1 text-xs text-slate-400">Live headline trends for the selected time window.</p>
            </div>
            <select aria-label="Trending time window" value={timeframe} onChange={(event) => setTimeframe(event.target.value)} className="rounded-lg border border-slate-700 bg-slate-900 px-2 py-2 text-xs text-slate-200">
              <option value="3h">Last 3 hours</option><option value="6h">Last 6 hours</option><option value="12h">Last 12 hours</option><option value="24h">Last 24 hours</option>
            </select>
          </div>

          <form onSubmit={submitSearch} className="mb-5 flex gap-2">
            <input value={topic} onChange={(event) => setTopic(event.target.value)} maxLength={160} aria-label="Trending topic search" placeholder="Search crypto, AI agents, Nvidia… (blank for latest)" className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-blue-500 focus:outline-none" />
            <button type="submit" disabled={loading} className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50">Search</button>
          </form>

          {error && <p role="alert" className="mb-4 rounded-lg border border-red-800 bg-red-950/50 p-3 text-sm text-red-300">{error}</p>}
          {loading && <p className="py-8 text-center text-sm text-slate-400">Loading current stories…</p>}
          {!loading && !error && availableItems.length === 0 && <p className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-sm text-slate-400">No available stories found. Try another topic.</p>}

          <div className="space-y-3">
            {availableItems.map((item) => (
              <article key={item.url} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                <p className="mb-2 text-[10px] uppercase tracking-wide text-amber-300">{item.source} · {item.published_at || "Recent"}</p>
                <h2 className="text-sm font-semibold text-white">{item.title}</h2>
                {item.summary && <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-slate-400">{item.summary}</p>}
                <div className="mt-3 flex flex-wrap gap-4">
                  <a href={item.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-blue-300 hover:text-blue-200">Read story <ExternalLink size={12} /></a>
                  <button type="button" disabled={isGenerating || isTopicCategoryUsed(topicUsage, item.url, "ai_news")} onClick={() => createFromTopic("ai_news", item)} className="inline-flex items-center gap-1 text-xs text-emerald-300 hover:text-emerald-200 disabled:opacity-50">Generate AI news post <Sparkles size={12} /></button>
                  <button type="button" disabled={isGenerating || isTopicCategoryUsed(topicUsage, item.url, "tech_meme")} onClick={() => createFromTopic("tech_meme", item)} className="inline-flex items-center gap-1 text-xs text-purple-300 hover:text-purple-200 disabled:opacity-50">Make meme <Sparkles size={12} /></button>
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>
    </main>
  );
}
