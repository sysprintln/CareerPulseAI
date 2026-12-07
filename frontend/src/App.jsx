import React, { useState, useEffect, useCallback } from "react";
import axios from "axios";
import { Target, CheckCircle2, AlertCircle, X, RefreshCw, LogOut, ListChecks, Power } from "lucide-react";
import SidebarQueue from "./components/SidebarQueue";
import LinkedInPreview from "./components/LinkedInPreview";
import FeedbackChat from "./components/FeedbackChat";
import MemeTemplateEditor from "./components/MemeTemplateEditor";
import PublishedPosts from "./components/PublishedPosts";
import TrendingPosts from "./components/TrendingPosts";
import PostAnalytics from "./components/PostAnalytics";
import { API_BASE } from "./api";

axios.defaults.withCredentials = true;

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [isAuthLoading, setIsAuthLoading] = useState(true);
  const [authenticatedEmail, setAuthenticatedEmail] = useState("");
  const [drafts, setDrafts] = useState([]);
  const [activeTab, setActiveTab] = useState("drafts");
  const [selectedCategory, setSelectedCategory] = useState("all");
  const [activeDraft, setActiveDraft] = useState(null);
  const [manualText, setManualText] = useState("");
  const [includeImage, setIncludeImage] = useState(true);
  const [publishLinkedIn, setPublishLinkedIn] = useState(true);
  const [publishReddit, setPublishReddit] = useState(false);
  const [redditConfigured, setRedditConfigured] = useState(false);
  const [autoPilotEnabled, setAutoPilotEnabled] = useState(false);
  const [isSavingAutoPilot, setIsSavingAutoPilot] = useState(false);
  const [uploadedMedia, setUploadedMedia] = useState(null);

  const [isGenerating, setIsGenerating] = useState(false);
  const [isActionBusy, setIsActionBusy] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);

  const [redisLatency, setRedisLatency] = useState(null);
  const [showMemeEditor, setShowMemeEditor] = useState(false);
  const [toast, setToast] = useState(null);
  const [isLinkedInConnected, setIsLinkedInConnected] = useState(false);
  const [linkedInStatus, setLinkedInStatus] = useState("disconnected");
  const [isLinkedInConnecting, setIsLinkedInConnecting] = useState(false);
  const [showRedditSetup, setShowRedditSetup] = useState(false);
  const [redditEndpoint, setRedditEndpoint] = useState("");
  const [redditManagedToken, setRedditManagedToken] = useState("");
  const [redditSubreddit, setRedditSubreddit] = useState("");
  const [isSavingRedditSetup, setIsSavingRedditSetup] = useState(false);

  const [deleteModal, setDeleteModal] = useState({
    show: false,
    threadId: null,
    processing: false,
    success: false,
    error: false,
    message: "",
  });

  const showToast = useCallback((type, message) => {
    setToast({ type, message });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(timer);
  }, [toast]);

  const refreshAutoPilotSetting = useCallback(async () => {
    try {
      const { data } = await axios.get(`${API_BASE}/api/settings/auto-pilot`);
      setAutoPilotEnabled(Boolean(data.enabled));
    } catch (err) {
      console.error("Failed to load auto-pilot setting:", err);
    }
  }, []);

  const handleAutoPilotToggle = async () => {
    if (isSavingAutoPilot) return;
    const nextEnabled = !autoPilotEnabled;
    setIsSavingAutoPilot(true);
    try {
      const { data } = await axios.put(`${API_BASE}/api/settings/auto-pilot`, {
        enabled: nextEnabled,
      });
      setAutoPilotEnabled(Boolean(data.enabled));
      showToast(
        "success",
        data.enabled
          ? "Auto-pilot enabled for new workflows. They will publish to LinkedIn automatically."
          : "Auto-pilot disabled. New workflows will wait for manual approval."
      );
    } catch (err) {
      showToast("error", err.response?.data?.detail || "Could not update auto-pilot setting.");
    } finally {
      setIsSavingAutoPilot(false);
    }
  };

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

  const refreshRedditStatus = useCallback(async () => {
    try {
      const { data } = await axios.get(`${API_BASE}/auth/reddit/status`);
      setRedditConfigured(Boolean(data.configured));
      if (data.subreddit) setRedditSubreddit(data.subreddit);
    } catch {
      setRedditConfigured(false);
    }
  }, []);

  useEffect(() => {
    if (isAuthenticated) refreshRedditStatus();
  }, [isAuthenticated, refreshRedditStatus]);

  const handleSaveRedditSetup = async (event) => {
    event.preventDefault();
    setIsSavingRedditSetup(true);
    try {
      await axios.post(`${API_BASE}/auth/reddit/configure`, {
        endpoint: redditEndpoint,
        managed_token: redditManagedToken,
        subreddit: redditSubreddit,
      });
      setRedditManagedToken("");
      await refreshRedditStatus();
      setShowRedditSetup(false);
      showToast("success", "Reddit Devvit connection saved to backend .env.");
    } catch (error) {
      showToast("error", error.response?.data?.detail || "Could not save Reddit connection.");
    } finally {
      setIsSavingRedditSetup(false);
    }
  };

  useEffect(() => {
    let active = true;
    axios
      .get(`${API_BASE}/auth/google/session`)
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
    return () => {
      active = false;
    };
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
    if (isAuthenticated) {
      fetchPending({ autoSelectFirst: true });
      refreshAutoPilotSetting();
    }
  }, [fetchPending, isAuthenticated, refreshAutoPilotSetting]);

  const handleSelectDraft = (draft) => {
    setActiveDraft(draft);
    setManualText(draft?.draft_text || "");
    setIncludeImage(true);
    setUploadedMedia(
      draft?.upload_media_url
        ? { media_url: draft.upload_media_url, media_type: draft.upload_media_type }
        : null
    );
  };

  const handleTriggerNew = async (category, topic = "") => {
    if (isGenerating || isActionBusy) return;
    setIsGenerating(true);
    try {
      const res = await axios.post(`${API_BASE}/api/workflows/trigger`, {
        category,
        topic: topic.trim() || null,
      });
      await fetchPending();
      if (res.data.draft) {
        setActiveDraft(res.data.draft);
        setManualText(res.data.draft?.draft_text || "");
        setUploadedMedia(null);
      }
      showToast(
        "success",
        res.data.status === "published"
          ? "Auto-pilot published this workflow to LinkedIn."
          : "New draft generated and queued for manual review."
      );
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
        {
          manual_text: manualText.trim() ? manualText : (activeDraft.draft_text || ""),
          include_image: includeImage,
          publish_linkedin: publishLinkedIn,
          publish_reddit: publishReddit,
        }
      );
      const postedTo = Object.keys(res.data.platform_results || {}).join(" and ") || "selected platform";
      const failedOn = Object.keys(res.data.platform_errors || {}).join(" and ");
      showToast(
        failedOn ? "error" : "success",
        `Published to ${postedTo}${res.data.reddit_url ? `: ${res.data.reddit_url}` : ""}${failedOn ? `. Failed on ${failedOn}; check Reddit credentials or backend logs.` : ""}`
      );
      setActiveDraft(null);
      setManualText("");
      setUploadedMedia(null);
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

  const handleDeleteDraft = async () => {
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

      if (activeDraft?.thread_id === threadId) {
        setActiveDraft(null);
        setManualText(res.data.draft?.draft_text || "");
        setUploadedMedia(null);
      }

      setDeleteModal({
        show: true,
        threadId,
        processing: false,
        success: true,
        error: false,
        message: res.data?.message || "Draft removed successfully.",
      });

      await fetchPending({ autoSelectFirst: true });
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

  const handleGoogleLogout = async () => {
    try {
      await axios.post(`${API_BASE}/auth/google/logout`);
    } finally {
      setIsAuthenticated(false);
      setAuthenticatedEmail("");
      setDrafts([]);
      setActiveDraft(null);
      setManualText("");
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
      setIsLinkedInConnecting(false);
    }
  };

  if (isAuthLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
        Checking sign-inâ€¦
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-950 px-4 text-slate-100">
        <section className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-8 text-center shadow-xl">
          <h1 className="text-xl font-semibold">AI Pulse Agent</h1>
          <p className="mt-2 text-sm text-slate-400">
            Sign in with an authorized Google account to continue.
          </p>
          <a
            href={`${API_BASE}/auth/google/login`}
            className="mt-6 inline-flex w-full items-center justify-center rounded-lg bg-white px-4 py-3 text-sm font-semibold text-slate-900 hover:bg-slate-200"
          >
            Continue with Google
          </a>
        </section>
      </main>
    );
  }

  const isDeleteFinished = deleteModal.success || deleteModal.error;

  return (
    <div className="app-shell flex h-screen bg-slate-950 overflow-hidden relative text-slate-100">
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

      {showRedditSetup && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form onSubmit={handleSaveRedditSetup} className="w-full max-w-lg space-y-4 rounded-xl border border-slate-700 bg-slate-900 p-6 shadow-2xl">
            <div>
              <h2 className="text-lg font-bold text-white">Configure Reddit via Devvit</h2>
              <p className="mt-1 text-xs text-slate-400">Install the ai-pulse-publisher Devvit app in your target subreddit, then enter its HTTPS external endpoint, managed token, and subreddit name.</p>
            </div>
            <label className="block text-xs text-slate-300">Devvit HTTPS external endpoint
              <input required type="url" value={redditEndpoint} onChange={(event) => setRedditEndpoint(event.target.value)} placeholder="https://app-subreddit-external.devvit.net/external/submit-post" className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
            </label>
            <label className="block text-xs text-slate-300">Managed token secret
              <input required type="password" autoComplete="new-password" value={redditManagedToken} onChange={(event) => setRedditManagedToken(event.target.value)} placeholder="Devvit managed token" className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
            </label>
            <label className="block text-xs text-slate-300">Target subreddit (without r/)
              <input required pattern="[A-Za-z0-9_]{2,21}" value={redditSubreddit} onChange={(event) => setRedditSubreddit(event.target.value)} placeholder="yoursubreddit" className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white" />
            </label>
            <p className="text-[11px] text-amber-300">The endpoint and token are saved to backend .env; the token is never returned to the browser.</p>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setShowRedditSetup(false)} disabled={isSavingRedditSetup} className="rounded-lg bg-slate-800 px-4 py-2 text-xs text-slate-300">Cancel</button>
              <button type="submit" disabled={isSavingRedditSetup} className="rounded-lg bg-orange-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-50">{isSavingRedditSetup ? "Savingâ€¦" : "Save Reddit setup"}</button>
            </div>
          </form>
        </div>
      )}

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

            {!deleteModal.processing && !isDeleteFinished && (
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
              {isDeleteFinished ? (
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
                    onClick={handleDeleteDraft}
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

      <aside className="app-nav flex h-screen w-16 shrink-0 flex-col items-center gap-2 border-r border-slate-800 bg-slate-900 py-4">
        <button type="button" onClick={() => setActiveTab("drafts")} className={`rounded-lg px-2 py-3 text-[10px] font-semibold [writing-mode:vertical-rl] ${activeTab === "drafts" ? "bg-blue-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}>Drafts</button>
        <button type="button" onClick={() => setActiveTab("published")} className={`rounded-lg px-2 py-3 text-[10px] font-semibold [writing-mode:vertical-rl] ${activeTab === "published" ? "bg-blue-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}>Published</button>
        <button type="button" onClick={() => setActiveTab("trending")} className={`rounded-lg px-2 py-3 text-[10px] font-semibold [writing-mode:vertical-rl] ${activeTab === "trending" ? "bg-blue-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}>Trending</button>
        <button type="button" onClick={() => setActiveTab("analytics")} className={`rounded-lg px-2 py-3 text-[10px] font-semibold [writing-mode:vertical-rl] ${activeTab === "analytics" ? "bg-blue-600 text-white" : "text-slate-400 hover:bg-slate-800"}`}>Analytics</button>
      </aside>

      {activeTab === "published" ? <PublishedPosts /> : activeTab === "trending" ? <TrendingPosts onGenerate={handleTriggerNew} isGenerating={isGenerating} /> : activeTab === "analytics" ? <PostAnalytics /> : <>
      <SidebarQueue
        drafts={drafts}
        selectedCategory={selectedCategory}
        setSelectedCategory={setSelectedCategory}
        activeDraft={activeDraft}
        setActiveDraft={handleSelectDraft}
        onTriggerNew={handleTriggerNew}
        isGenerating={isGenerating}
        redisLatency={redisLatency}
        onFeedback={handleSendFeedback}
        onDeleteDraft={showDeleteConfirm}
        fetchPending={fetchPending}
      />

      <div className="app-workspace flex-1 flex flex-col min-w-0 h-screen">
        <header className="h-12 px-6 border-b border-slate-800/80 bg-slate-900/50 flex items-center justify-between shrink-0">
          <span className="flex items-center gap-1.5 text-xs text-slate-400" title="Pending queue">
            <ListChecks size={16} />
            <strong className="text-slate-200">{drafts.length}</strong>
          </span>

          <div className="flex items-center gap-2">
            <button
              type="button"
              role="switch"
              aria-checked={autoPilotEnabled}
              onClick={handleAutoPilotToggle}
              disabled={isSavingAutoPilot}
              title={autoPilotEnabled ? "Auto-pilot on: new workflows publish automatically" : "Auto-pilot off: new workflows wait for manual approval"}
              className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold transition disabled:cursor-wait disabled:opacity-60 ${autoPilotEnabled ? "border-amber-500/50 bg-amber-500/10 text-amber-300" : "border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700"}`}
            >
              <Power size={14} />
              Auto-pilot {autoPilotEnabled ? "ON" : "OFF"}
              <span className={`relative h-4 w-7 rounded-full transition ${autoPilotEnabled ? "bg-amber-500" : "bg-slate-600"}`}>
                <span className={`absolute top-0.5 h-3 w-3 rounded-full bg-white transition ${autoPilotEnabled ? "left-3.5" : "left-0.5"}`} />
              </span>
            </button>
            <span className="max-w-40 truncate text-xs text-slate-500" title={authenticatedEmail}>{authenticatedEmail}</span>
            <button
              type="button"
              onClick={refreshLinkedInStatus}
              aria-label={`Google signed in as ${authenticatedEmail}`}
              title={`Google: ${authenticatedEmail}`}
              className="rounded-lg p-2 text-sm font-bold text-white bg-emerald-700 hover:bg-emerald-600"
            >G</button>
            <button
              type="button"
              onClick={isLinkedInConnected ? refreshLinkedInStatus : handleLinkedInConnect}
              disabled={isLinkedInConnecting}
              aria-label={isLinkedInConnected ? "LinkedIn connected" : "Connect LinkedIn"}
              title={`LinkedIn: ${isLinkedInConnected ? "connected" : linkedInStatus}`}
              className={`rounded-lg p-2 text-xs font-bold text-white disabled:opacity-50 ${isLinkedInConnected ? "bg-emerald-700 hover:bg-emerald-600" : "bg-red-700 hover:bg-red-600"}`}
            >in</button>

            <button
              type="button"
              onClick={() => fetchPending({ showSpinner: true })}
              disabled={isRefreshing}
              title="Refresh pending queue"
              aria-label="Refresh pending queue"
              className="rounded-lg border border-slate-700/80 bg-slate-800/80 p-2 text-slate-300 transition hover:bg-slate-800 hover:text-white disabled:opacity-50"
            >
              <RefreshCw size={15} className={isRefreshing ? "animate-spin" : ""} />
            </button>

            <button
              type="button"
              onClick={() => setShowRedditSetup(true)}
              aria-label={redditConfigured ? `Reddit configured for r/${redditSubreddit}` : "Configure Reddit"}
              title={redditConfigured ? `Reddit: r/${redditSubreddit}` : "Configure Reddit Devvit connection"}
              className={`rounded-lg p-2 text-xs font-bold text-white ${redditConfigured ? "bg-emerald-700 hover:bg-emerald-600" : "bg-red-700 hover:bg-red-600"}`}
            >R</button>
            <button
              type="button"
              onClick={handleGoogleLogout}
              aria-label="Sign out"
              title="Sign out"
              className="rounded-lg bg-slate-800 p-2 text-slate-300 hover:bg-red-700 hover:text-white"
            >
              <LogOut size={16} />
            </button>

            <button
              type="button"
              onClick={() => setShowMemeEditor(true)}
              aria-label="Open meme box editor"
              title="Meme Box Editor"
              className="rounded-lg border border-slate-700 bg-slate-800 p-2 text-blue-400 transition hover:bg-slate-700"
            >
              <Target size={16} />
            </button>
          </div>
        </header>

        <LinkedInPreview
          draft={activeDraft}
          manualText={manualText}
          setManualText={setManualText}
          uploadedMedia={uploadedMedia}
          setUploadedMedia={setUploadedMedia}
          includeImage={includeImage}
          setIncludeImage={setIncludeImage}
        />
      </div>

      <FeedbackChat
        draft={activeDraft}
        onSendFeedback={handleSendFeedback}
        onApprove={handleApprove}
        includeImage={includeImage}
        setIncludeImage={setIncludeImage}
        publishLinkedIn={publishLinkedIn}
        setPublishLinkedIn={setPublishLinkedIn}
        publishReddit={publishReddit}
        setPublishReddit={setPublishReddit}
        redditConfigured={redditConfigured}
        hasImage={Boolean(activeDraft?.meme_web_url || uploadedMedia?.media_url)}
        isBusy={isActionBusy || isGenerating}
      />
      </>}
    </div>
  );
}
