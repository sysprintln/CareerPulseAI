import React, { useCallback, useEffect, useMemo, useState } from "react";
import axios from "axios";
import { RefreshCw } from "lucide-react";
import { API_BASE } from "../api";

const CATEGORY_LABELS = {
  ai_news: "AI News",
  ai_jobs: "AI Jobs",
  ai_scam: "AI Scams",
  tech_meme: "Tech Memes",
};
const CATEGORY_COLORS = {
  ai_news: "bg-blue-500",
  ai_jobs: "bg-emerald-500",
  ai_scam: "bg-rose-500",
  tech_meme: "bg-amber-500",
};
const CATEGORY_TEXT_COLORS = {
  ai_news: "text-blue-300",
  ai_jobs: "text-emerald-300",
  ai_scam: "text-rose-300",
  tech_meme: "text-amber-300",
};
const CATEGORIES = Object.keys(CATEGORY_LABELS);

export default function PostAnalytics() {
  const [days, setDays] = useState(30);
  const [analytics, setAnalytics] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await axios.get(`${API_BASE}/api/posts/analytics`, { params: { days } });
      setAnalytics(data);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Could not load published-post analytics.");
    } finally {
      setLoading(false);
    }
  }, [days]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  const maxDaily = useMemo(
    () => Math.max(1, ...(analytics?.dates || []).map((item) => item.total)),
    [analytics]
  );
  const chartDates = analytics?.dates || [];

  return (
    <main className="flex-1 min-w-0 h-screen overflow-y-auto bg-slate-950 p-5 text-slate-100 md:p-8">
      <div className="mx-auto max-w-6xl space-y-6">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-blue-300">Publishing overview</p>
            <h1 className="mt-1 text-2xl font-bold text-white">Tracking</h1>
            <p className="mt-1 text-sm text-slate-400">Date-wise published counts for jobs, news, scams, and memes.</p>
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="tracking-days" className="text-xs text-slate-400">Date range</label>
            <select id="tracking-days" value={days} onChange={(event) => setDays(Number(event.target.value))} className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-white">
              <option value={7}>7 days</option>
              <option value={30}>30 days</option>
              <option value={90}>90 days</option>
              <option value={365}>12 months</option>
            </select>
            <button type="button" onClick={loadAnalytics} disabled={loading} aria-label="Refresh analytics" className="rounded-lg border border-slate-700 bg-slate-900 p-2 text-slate-300 hover:bg-slate-800 disabled:opacity-50">
              <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
            </button>
          </div>
        </header>

        {error && <div role="alert" className="rounded-lg border border-rose-800 bg-rose-950/40 p-3 text-sm text-rose-300">{error}</div>}

        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
            <p className="text-xs text-slate-400">Published in range</p>
            <p className="mt-2 text-3xl font-bold text-white">{loading ? "…" : analytics?.total ?? 0}</p>
          </div>
          {CATEGORIES.map((category) => (
            <div key={category} className="rounded-xl border border-slate-800 bg-slate-900 p-4">
              <p className="text-xs text-slate-400">{CATEGORY_LABELS[category]}</p>
              <p className={`mt-2 text-3xl font-bold ${CATEGORY_TEXT_COLORS[category]}`}>{loading ? "…" : analytics?.totals?.[category] ?? 0}</p>
            </div>
          ))}
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900 p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold text-white">Daily publishing trend</h2>
              <p className="mt-1 text-xs text-slate-400">Stacked bars show each category’s share of daily posts.</p>
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-2">
              {CATEGORIES.map((category) => (
                <span key={category} className="inline-flex items-center gap-1.5 text-xs text-slate-400">
                  <span className={`h-2.5 w-2.5 rounded-sm ${CATEGORY_COLORS[category]}`} />{CATEGORY_LABELS[category]}
                </span>
              ))}
            </div>
          </div>

          {loading ? (
            <p className="py-16 text-center text-sm text-slate-500">Loading analytics…</p>
          ) : chartDates.length === 0 ? (
            <p className="py-16 text-center text-sm text-slate-500">No published posts in this date range.</p>
          ) : (
            <div className="mt-6 overflow-x-auto pb-2">
              <div className="flex h-64 min-w-full items-end gap-1 border-b border-l border-slate-700 px-2">
                {chartDates.map((item) => (
                  <div key={item.date} title={`${item.date}: ${item.total} posts`} className="group flex h-full min-w-[16px] flex-1 flex-col justify-end">
                    <div className="flex flex-col-reverse overflow-hidden rounded-t-sm" style={{ height: `${Math.max((item.total / maxDaily) * 90, 3)}%` }}>
                      {CATEGORIES.map((category) => item.categories?.[category] > 0 ? (
                        <div key={category} className={`w-full ${CATEGORY_COLORS[category]}`} style={{ height: `${(item.categories[category] / item.total) * 100}%` }} />
                      ) : null)}
                    </div>
                    <span className="mt-2 h-4 overflow-hidden text-center text-[9px] text-slate-500">{chartDates.length <= 14 || item.date.endsWith("-01") ? item.date.slice(5) : ""}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        <section className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900">
          <div className="border-b border-slate-800 p-4">
            <h2 className="font-semibold text-white">Daily category counts</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[620px] text-left text-sm">
              <thead className="bg-slate-950/60 text-xs text-slate-400">
                <tr><th className="px-4 py-3">Date</th>{CATEGORIES.map((category) => <th key={category} className="px-4 py-3">{CATEGORY_LABELS[category]}</th>)}<th className="px-4 py-3">Total</th></tr>
              </thead>
              <tbody>
                {chartDates.slice().reverse().map((item) => (
                  <tr key={item.date} className="border-t border-slate-800 text-slate-300">
                    <td className="px-4 py-3 font-medium text-white">{item.date}</td>
                    {CATEGORIES.map((category) => <td key={category} className="px-4 py-3">{item.categories?.[category] || 0}</td>)}
                    <td className="px-4 py-3 font-semibold text-white">{item.total}</td>
                  </tr>
                ))}
                {!loading && chartDates.length === 0 && <tr><td colSpan={6} className="px-4 py-8 text-center text-slate-500">No data for this period.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </main>
  );
}
