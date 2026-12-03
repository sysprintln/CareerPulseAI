import React, { useState, useEffect } from "react";
import axios from "axios";
import { X, Save, Loader2, CheckCircle2, AlertCircle } from "lucide-react";

const API_BASE =
  (typeof import.meta !== "undefined" && import.meta.env?.VITE_API_BASE) ||
  (typeof process !== "undefined" && process.env?.REACT_APP_API_BASE) ||
  "http://localhost:8000";

const COORD_FIELDS = [
  { key: "x", label: "X (px)" },
  { key: "y", label: "Y (px)" },
  { key: "w", label: "Width" },
  { key: "h", label: "Height" },
];

export default function MemeTemplateEditor({ onClose }) {
  const [tplId, setTplId] = useState("custom_template");
  const [tplName, setTplName] = useState("Custom Tech Meme");
  const [filePath, setFilePath] = useState("assets/memes/templates/drake.jpg");
  const [topBox, setTopBox] = useState({ label: "top", x: 350, y: 40, w: 320, h: 220 });
  const [bottomBox, setBottomBox] = useState({ label: "bottom", x: 350, y: 340, w: 320, h: 220 });

  const [isSaving, setIsSaving] = useState(false);
  const [status, setStatus] = useState({ type: null, message: "" }); // type: "success" | "error" | null

  // Close modal on Escape key
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === "Escape" && onClose) onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  const updateBoxCoord = (setter, key, rawValue) => {
    const num = rawValue === "" ? 0 : Number(rawValue);
    setter((prev) => ({ ...prev, [key]: Number.isNaN(num) ? 0 : num }));
    if (status.type) setStatus({ type: null, message: "" });
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (!tplId.trim() || !tplName.trim() || !filePath.trim() || isSaving) return;

    setIsSaving(true);
    setStatus({ type: null, message: "" });

    try {
      await axios.post(`${API_BASE}/api/memes/templates`, {
        id: tplId.trim(),
        name: tplName.trim(),
        file_path: filePath.trim(),
        box_coordinates_json: [topBox, bottomBox],
      });
      setStatus({
        type: "success",
        message: "Saved bounding-box coordinates to PostgreSQL!",
      });
    } catch (err) {
      const detail =
        err.response?.data?.detail ||
        err.message ||
        "Failed to save meme template.";
      setStatus({ type: "error", message: String(detail) });
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="meme-editor-title"
      className="fixed inset-0 bg-black/75 backdrop-blur-xs flex items-center justify-center z-50 p-6"
    >
      <form
        onSubmit={handleSave}
        className="bg-slate-900 border border-slate-700 rounded-2xl p-6 max-w-lg w-full text-slate-100 space-y-4 shadow-2xl"
      >
        {/* Header */}
        <div className="flex justify-between items-center border-b border-slate-800 pb-3">
          <h3 id="meme-editor-title" className="font-bold text-base flex items-center gap-2">
            <span>🎯</span> Visual Meme Coordinate Editor
          </h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="flex items-center gap-1 text-xs text-slate-400 hover:text-white transition cursor-pointer"
          >
            <X size={15} /> Close
          </button>
        </div>

        {/* Template Metadata */}
        <div className="grid grid-cols-2 gap-3 text-xs">
          <div>
            <label htmlFor="tpl-id" className="block text-slate-400 mb-1">
              Template ID
            </label>
            <input
              id="tpl-id"
              required
              value={tplId}
              onChange={(e) => setTplId(e.target.value)}
              className="w-full p-2 rounded-lg bg-slate-800 border border-slate-700 focus:border-blue-500 focus:outline-none font-mono"
            />
          </div>
          <div>
            <label htmlFor="tpl-name" className="block text-slate-400 mb-1">
              Template Name
            </label>
            <input
              id="tpl-name"
              required
              value={tplName}
              onChange={(e) => setTplName(e.target.value)}
              className="w-full p-2 rounded-lg bg-slate-800 border border-slate-700 focus:border-blue-500 focus:outline-none"
            />
          </div>
        </div>

        <div className="text-xs">
          <label htmlFor="tpl-path" className="block text-slate-400 mb-1">
            Template File Path
          </label>
          <input
            id="tpl-path"
            required
            value={filePath}
            onChange={(e) => setFilePath(e.target.value)}
            placeholder="assets/memes/templates/drake.jpg"
            className="w-full p-2 rounded-lg bg-slate-800 border border-slate-700 focus:border-blue-500 focus:outline-none font-mono"
          />
        </div>

        {/* Bounding Box Coordinates */}
        <div className="text-xs space-y-3 pt-1">
          <div>
            <p className="font-semibold text-blue-400 mb-1.5">
              Top Caption Bounding Box
            </p>
            <div className="grid grid-cols-4 gap-2">
              {COORD_FIELDS.map(({ key, label }) => (
                <div key={key}>
                  <label className="block text-[10px] text-slate-400 mb-0.5">
                    {label}
                  </label>
                  <input
                    type="number"
                    min="0"
                    value={topBox[key]}
                    onChange={(e) => updateBoxCoord(setTopBox, key, e.target.value)}
                    className="w-full p-2 rounded-lg bg-slate-800 border border-slate-700 focus:border-blue-500 focus:outline-none font-mono"
                  />
                </div>
              ))}
            </div>
          </div>

          <div>
            <p className="font-semibold text-emerald-400 mb-1.5">
              Bottom Caption Bounding Box
            </p>
            <div className="grid grid-cols-4 gap-2">
              {COORD_FIELDS.map(({ key, label }) => (
                <div key={key}>
                  <label className="block text-[10px] text-slate-400 mb-0.5">
                    {label}
                  </label>
                  <input
                    type="number"
                    min="0"
                    value={bottomBox[key]}
                    onChange={(e) => updateBoxCoord(setBottomBox, key, e.target.value)}
                    className="w-full p-2 rounded-lg bg-slate-800 border border-slate-700 focus:border-emerald-500 focus:outline-none font-mono"
                  />
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Feedback Banner */}
        {status.type === "success" && (
          <p className="text-xs text-emerald-400 flex items-center gap-1.5 bg-emerald-950/50 border border-emerald-800/60 p-2.5 rounded-lg">
            <CheckCircle2 size={14} className="shrink-0" />
            <span>{status.message}</span>
          </p>
        )}
        {status.type === "error" && (
          <p className="text-xs text-red-400 flex items-center gap-1.5 bg-red-950/50 border border-red-800/60 p-2.5 rounded-lg">
            <AlertCircle size={14} className="shrink-0" />
            <span>{status.message}</span>
          </p>
        )}

        {/* Submit Action */}
        <button
          type="submit"
          disabled={isSaving}
          className="w-full py-2.5 px-4 bg-blue-600 hover:bg-blue-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-xl text-xs font-bold flex items-center justify-center gap-2 transition cursor-pointer shadow-md"
        >
          {isSaving ? (
            <>
              <Loader2 size={15} className="animate-spin" />
              <span>Saving to PostgreSQL...</span>
            </>
          ) : (
            <>
              <Save size={15} />
              <span>Save Coordinates to PostgreSQL</span>
            </>
          )}
        </button>
      </form>
    </div>
  );
}