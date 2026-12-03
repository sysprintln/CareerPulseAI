import React, { useState, useEffect, useCallback } from "react";
import axios from "axios";
import { Target, CheckCircle2, AlertCircle, X, RefreshCw } from "lucide-react";
import SidebarQueue from "./components/SidebarQueue";
import LinkedInPreview from "./components/LinkedInPreview";
import FeedbackChat from "./components/FeedbackChat";
import MemeTemplateEditor from "./components/MemeTemplateEditor";

const API_BASE =
  (typeof import.meta !== "undefined" && import.meta.env?.VITE_API_BASE) ||
  (typeof process !== "undefined" && process.env?.REACT_APP_API_BASE) ||
  "http://localhost:8000";

axios.defaults.withCredentials = true;

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [isAuthLoading, setIsAuthLoading] = useState(true);
  const [authenticatedEmail, setAuthenticatedEmail] = useState("");
  const [drafts, setDrafts] = useState([]);
  const [selectedCategory, setSelectedCategory] = useState("all");
  const [activeDraft, setActiveDraft] = useState(null);
  const [manualText, setManualText] = useState("");

  const [isGenerating, setIsGenerating] = useState(false);
  const [isActionBusy, setIsActionBusy] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);

  const [redisLatency, setRedisLatency] = useState(null);
  const [showMemeEditor, setShowMemeEditor] = useState(false);
  const [toast, setToast] = useState(null);
  const [isLinkedInConnected, setIsLinkedInConnected] = useState(false);
  const [linkedInStatus, setLinkedInStatus] = useState("disconnected");
  const [includeImage, setIncludeImage] = useState(true);
  const [isLinkedInConnecting, setIsLinkedInConnecting] = useState(false);

  const showToast = useCallback((type, message) => {
    setToast({ type, message });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(timer);
  }, [toast]);

  const refreshLinkedInStatus = useCallback(async () => {
    try {
      const response = await axios.get(`${API_BASE}/auth/linkedin/status`);
      const connected = Boolean(response.data?.connected);
      setIsLinkedInConnected(connected);
      setLinkedInStatus(connected ? "connected" : "disconnected");
    } catch (err) {
      setIsLinkedInConnected(false);
      setLinkedInStatus("unavailable");
      console.error("Failed to check LinkedIn connection:", err);
    }
  }, []);

  useEffect(() => {
    let active = true;
    axios.get(`${API_BASE}/auth/google/session`)
      .then(({ data }) => {
        if (!active) return;
        setIsAuthenticated(Boolean(data.authenticated));
        setAuthenticatedEmail(data.email || "");
      })
      .catch(() => {
        if (active) setIsAuthenticated(false);
      })
      .finally(() => {
        if (active) setIsAuthLoading(false);
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const linkedInResult = params.get("linkedin");
    if (linkedInResult === "connected") {
      setIsLinkedInConnected(true);
      setLinkedInStatus("connected");
      showToast("success", "LinkedIn connected successfully.");
      window.history.replaceState({}, document.title, window.location.pathname);
    }
    if (params.get("login") === "success") {
      window.history.replaceState({}, document.title, window.location.pathname);
    }
    if (isAuthenticated) refreshLinkedInStatus();
  }, [showToast, refreshLinkedInStatus, isAuthenticated]);

  const fetchPending = useCallback(
    async ({ autoSelectFirst = false, showSpinner = false } = {}) => {
      if (showSpinner) setIsRefreshing(true);
      try {
        const res = await axios.get(`${API_BASE}/api/workflows/pending`);
        const pendingList = res.data.drafts || [];
        setDrafts(pendingList);
        setRedisLatency(res.data.redis_latency_ms ?? null);

        setActiveDraft((current) => {
          if (current) {
            const updated = pendingList.find(
              (d) => d.thread_id === current.thread_id
            );
            return updated || (autoSelectFirst ? pendingList[0] || null : null);
          }
          return autoSelectFirst ? pendingList[0] || null : null;
        });
      } catch (err) {
        console.error("Failed to fetch pending threads:", err);
        showToast(
          "error",
          err.response?.data?.detail || "Failed to connect to FastAPI backend."
        );
      } finally {
        if (showSpinner) setIsRefreshing(false);
      }
    },
    [showToast]
  );

  useEffect(() => {
    if (isAuthenticated) fetchPending({ autoSelectFirst: true });
  }, [fetchPending, isAuthenticated]);

  const handleTriggerNew = async (category) => {
    if (isGenerating || isActionBusy) return;
    setIsGenerating(true);
    try {
      const res = await axios.post(`${API_BASE}/api/workflows/trigger`, {
        category,
      });
      await fetchPending();
      if (res.data.draft) {
        setActiveDraft(res.data.draft);
      }
      showToast("success", "New draft generated and queued for review.");
    } catch (err) {
      showToast(
        "error",
        err.response?.data?.detail || "Failed to trigger new LangGraph draft."
      );
    } finally {
      setIsGenerating(false);
    }
  };

  const handleSendFeedback = async (feedback) => {
    if (!activeDraft || isActionBusy || isGenerating) return;
    setIsActionBusy(true);
    try {
      const res = await axios.post(
        `${API_BASE}/api/workflows/${activeDraft.thread_id}/feedback`,
        { feedback }
      );
      if (res.data.draft) {
        setActiveDraft(res.data.draft);
      }
      await fetchPending();
    } catch (err) {
      showToast(
        "error",
        err.response?.data?.detail || "Agent failed to revise draft."
      );
    } finally {
      setIsActionBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!activeDraft || isActionBusy || isGenerating) return;
    setIsActionBusy(true);
    try {
      const res = await axios.post(
        `${API_BASE}/api/workflows/${activeDraft.thread_id}/approve`,
        { manual_text: manualText, include_image: includeImage }
      );
      showToast(
        "success",
        `Published to LinkedIn! URN: ${res.data.linkedin_urn}`
      );
      setActiveDraft(null);
      await fetchPending({ autoSelectFirst: true });
    } catch (err) {
      showToast(
        "error",
        err.response?.data?.detail || "Failed to publish post to LinkedIn."
      );
    } finally {
      setIsActionBusy(false);
    }
  };

  const handleGoogleLogout = async () => {
    try {
      await axios.post(`${API_BASE}/auth/google/logout`);
    } finally {
      setIsAuthenticated(false);
      setAuthenticatedEmail("");
      setDrafts([]);
      setActiveDraft(null);
    }
  };

  const handleLinkedInConnect = async () => {
    if (isLinkedInConnecting) return;
    setIsLinkedInConnecting(true);
    setLinkedInStatus("connecting");
    try {
      window.location.href = `${API_BASE}/auth/linkedin/login`;
    } catch (err) {
      setLinkedInStatus("disconnected");
      showToast("error", "Failed to initiate LinkedIn connection.");
    } finally {
      setIsLinkedInConnecting(false);
    }
  };

  if (isAuthLoading) {
    return <div className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">Checking sign-in…</div>;
  }

  if (!isAuthenticated) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-950 px-4 text-slate-100">
        <section className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-8 text-center shadow-xl">
          <h1 className="text-xl font-semibold">AI Pulse Agent</h1>
          <p className="mt-2 text-sm text-slate-400">Sign in with an authorized Google account to continue.</p>
          <a href={`${API_BASE}/auth/google/login`} className="mt-6 inline-flex w-full items-center justify-center rounded-lg bg-white px-4 py-3 text-sm font-semibold text-slate-900 hover:bg-slate-200">
            Continue with Google
          </a>
        </section>
      </main>
    );
  }

  return (
    <div className="flex h-screen bg-slate-950 overflow-hidden relative text-slate-100">
      {toast && (
        <div
          role="status"
          className={`fixed bottom-5 left-1/2 -translate-x-1/2 z-50 flex items-center gap-2.5 px-4 py-3 rounded-xl shadow-2xl border text-xs font-medium transition-all ${
            toast.type === "success"
              ? "bg-emerald-950/95 border-emerald-700 text-emerald-200"
              : "bg-red-950/95 border-red-700 text-red-200"
          }`}
        >
          {toast.type === "success" ? (
            <CheckCircle2 size={16} className="text-emerald-400 shrink-0" />
          ) : (
            <AlertCircle size={16} className="text-red-400 shrink-0" />
          )}
          <span>{toast.message}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label="Dismiss notification"
            className="ml-2 text-slate-400 hover:text-white cursor-pointer"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {showMemeEditor && (
        <MemeTemplateEditor onClose={() => setShowMemeEditor(false)} />
      )}

      <SidebarQueue
        drafts={drafts}
        selectedCategory={selectedCategory}
        setSelectedCategory={setSelectedCategory}
        activeDraft={activeDraft}
        setActiveDraft={setActiveDraft}
        onTriggerNew={handleTriggerNew}
        isGenerating={isGenerating}
        redisLatency={redisLatency}
      />

      <div className="flex-1 flex flex-col min-w-0 h-screen">
        <header className="h-12 px-6 border-b border-slate-800/80 bg-slate-900/50 flex items-center justify-between shrink-0">
          <span className="text-xs text-slate-400">
            Pending Queue:{" "}
            <strong className="text-slate-200">{drafts.length}</strong>{" "}
            {drafts.length === 1 ? "thread" : "threads"}
          </span>

          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-500">{authenticatedEmail}</span>
            <button type="button" onClick={handleGoogleLogout} className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800">Sign out</button>
            {isLinkedInConnected ? (
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <CheckCircle2
                  size={13}
                  className="text-emerald-400 shrink-0"
                />{" "}
                Connected
              </div>
            ) : (
              <button
                type="button"
                onClick={handleLinkedInConnect}
                disabled={isLinkedInConnecting}
                className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-slate-800/80 text-slate-300 hover:bg-slate-700 border border-slate-700/80 transition cursor-pointer disabled:opacity-50"
                title={`LinkedIn: ${linkedInStatus}`}
              >
                <RefreshCw
                  size={13}
                  className={isLinkedInConnecting ? "animate-spin" : ""}
                />{" "}
                Connect
              </button>
            )}

            {linkedInStatus && (
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <span>{linkedInStatus}</span>
              </div>
            )}

            <button
              type="button"
              onClick={() => fetchPending({ showSpinner: true })}
              disabled={isRefreshing}
              title="Refresh pending queue"
              className="flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg bg-slate-800/80 text-slate-300 hover:bg-slate-800 hover:text-white border border-slate-700/80 transition cursor-pointer disabled:opacity-50"
            >
              <RefreshCw
                size={13}
                className={isRefreshing ? "animate-spin" : ""}
              />
              Refresh
            </button>

            <button
              type="button"
              onClick={() => setShowMemeEditor(true)}
              className="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-slate-800 text-slate-200 hover:bg-slate-700 border border-slate-700 transition cursor-pointer"
            >
              <Target size={13} className="text-blue-400" />
              Meme Box Editor
            </button>
          </div>
        </header>

        <LinkedInPreview
          draft={activeDraft}
          manualText={manualText}
          setManualText={setManualText}
        />
      </div>

      <FeedbackChat
        draft={activeDraft}
        onSendFeedback={handleSendFeedback}
        onApprove={handleApprove}
        includeImage={includeImage}
        setIncludeImage={setIncludeImage}
        isBusy={isActionBusy || isGenerating}
      />
    </div>
  );
}