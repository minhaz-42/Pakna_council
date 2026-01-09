import React, { useRef, useState, useEffect } from "react";
import { useCouncilStore } from "../store/councilStore";

// Subcomponent: Status indicator
function StatusBadge({ status }: { status: "idle" | "running" | "complete" }) {
  const color =
    status === "idle"
      ? "bg-[#1f2933] text-[#9ca3af]"
      : status === "running"
      ? "bg-[#38bdf8] text-[#0b0f14]"
      : "bg-[#22c55e] text-[#0b0f14]";
  const label =
    status === "idle" ? "Idle" : status === "running" ? "Running" : "Complete";
  return (
    <span
      className={`inline-block px-2 py-0.5 rounded font-mono text-xs font-semibold border border-[#1f2933] ${color}`}
      aria-live="polite"
    >
      {label}
    </span>
  );
}

// Subcomponent: Drag-and-drop upload
function ImageDropzone({ onFile, preview }: { onFile: (f: File) => void; preview: string | null }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = useState(false);
  return (
    <div
      className={`relative flex flex-col items-center justify-center border-2 border-dashed rounded-lg transition-colors duration-75 ${
        dragActive ? "border-[#38bdf8] bg-[#1f2933]" : "border-[#1f2933] bg-[#111827]/80"
      } min-h-[160px] w-full cursor-pointer focus-within:ring-2 focus-within:ring-[#38bdf8]`}
      tabIndex={0}
      onClick={() => inputRef.current?.click()}
      onDragOver={e => {
        e.preventDefault();
        setDragActive(true);
      }}
      onDragLeave={e => {
        e.preventDefault();
        setDragActive(false);
      }}
      onDrop={e => {
        e.preventDefault();
        setDragActive(false);
        const file = e.dataTransfer.files?.[0];
        if (file) onFile(file);
      }}
    >
      <input
        ref={inputRef}
        type="file"
        accept="image/*,.dcm"
        className="hidden"
        onChange={e => {
          const file = e.target.files?.[0];
          if (file) onFile(file);
        }}
      />
      {preview ? (
        <img
          src={preview}
          alt="Preview"
          className="max-h-32 rounded shadow border border-[#1f2933] object-contain bg-[#0b0f14]"
        />
      ) : (
        <div className="flex flex-col items-center justify-center text-[#9ca3af] text-sm font-mono select-none">
          <span>Drag & drop or click to upload</span>
          <span className="text-xs mt-1">(JPG, PNG, DICOM)</span>
        </div>
      )}
    </div>
  );
}

export default function LlavaVLMPage() {
  const setView = useCouncilStore(s => s.setView);
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [prompt, setPrompt] = useState("");
  const [output, setOutput] = useState<string>("");
  const [status, setStatus] = useState<"idle" | "running" | "complete">("idle");
  const [error, setError] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const sseRef = useRef<EventSource | null>(null);
  const [processing, setProcessing] = useState(false);

  // Reset state on image or prompt change
  useEffect(() => {
    setOutput("");
    setStatus("idle");
    setError(null);
    setSessionId(null);
    if (sseRef.current) sseRef.current.close();
    // eslint-disable-next-line
  }, [image, prompt]);

  // Handle image upload
  const handleFile = (file: File) => {
    setImage(file);
    setImagePreview(URL.createObjectURL(file));
  };

  // Run analysis
  const handleRun = async () => {
    if (!image || !prompt.trim()) return;
    setProcessing(true);
    setStatus("running");
    setOutput("");
    setError(null);
    // 1. Upload image
    let imageId: string | null = null;
    try {
      const formData = new FormData();
      formData.append("image", image);
      const res = await fetch("/api/vision-council/upload/", {
        method: "POST",
        body: formData,
      });
      if (!res.ok) throw new Error("Image upload failed");
      const data = await res.json();
      imageId = data.image_id;
    } catch (e: any) {
      setError(e.message || "Image upload failed");
      setStatus("idle");
      setProcessing(false);
      return;
    }
    // 2. Start stream
    try {
      const res = await fetch("/api/vision-council/stream/start/", {
        method: "POST",
        body: JSON.stringify({ image_id: imageId, prompt }),
        headers: { "Content-Type": "application/json" },
      });
      if (!res.ok) throw new Error("Failed to start analysis");
      const data = await res.json();
      setSessionId(data.session_id);
      // 3. Open SSE
      const es = new EventSource(`/api/vision-council/stream/?id=${data.session_id}`);
      sseRef.current = es;
      es.addEventListener("model_start", () => setStatus("running"));
      es.addEventListener("model_token", (e: any) => {
        try {
          const { token } = JSON.parse(e.data);
          setOutput(prev => prev + token);
        } catch {}
      });
      es.addEventListener("model_done", () => setStatus("complete"));
      es.addEventListener("model_answer", (e: any) => {
        const { answer } = JSON.parse(e.data);
        setOutput(answer);
        setStatus("complete");
        setProcessing(false);
        es.close();
      });
      es.addEventListener("error", () => {
        setError("Streaming error");
        setStatus("idle");
        setProcessing(false);
        es.close();
      });
    } catch (e: any) {
      setError(e.message || "Failed to start analysis");
      setStatus("idle");
      setProcessing(false);
    }
  };

  // Keyboard accessibility: run on Ctrl+Enter
  const handlePromptKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      if (!processing) handleRun();
    }
  };

  return (
    <div className="min-h-screen bg-[#0b0f14] text-[#e5e7eb] flex flex-col">
      {/* Top Bar */}
      <header className="w-full border-b border-[#1f2933] bg-[#111827] flex items-center justify-between px-6 py-3">
        <button
          className="text-[#38bdf8] font-mono text-sm px-2 py-1 rounded focus:outline-none focus:ring-2 focus:ring-[#38bdf8]"
          onClick={() => setView("chat")}
        >
          ← Back
        </button>
        <div className="flex-1 flex justify-center">
          <span className="font-semibold text-base text-[#e5e7eb] tracking-wide">LLaVA 7B · Visual Language Model</span>
        </div>
        <div className="w-24" /> {/* Spacer for symmetry */}
      </header>
      {/* Divider */}
      <div className="w-full h-px bg-[#1f2933]" />
      {/* Main Card */}
      <main className="flex-1 flex flex-col items-center justify-center px-4 py-8 overflow-auto">
        <section className="w-full max-w-3xl mx-auto bg-[#111827] border border-[#1f2933] rounded-xl shadow-lg p-10 flex flex-col gap-8 overflow-auto">
          {/* Title and subtitle */}
          <div>
            <h1 className="font-semibold text-2xl mb-1 text-[#e5e7eb]">LLaVA 7B Visual Language Model</h1>
            <p className="text-[#9ca3af] text-sm">Analyze images with LLaVA 7B. Upload an image and enter a prompt to get a detailed description or answer.</p>
          </div>
          {/* Image Upload */}
          <ImageDropzone onFile={handleFile} preview={imagePreview} />
          {/* Prompt Input */}
          <div>
            <label htmlFor="llava-prompt" className="block text-[#e5e7eb] font-semibold mb-1">Prompt</label>
            <textarea
              id="llava-prompt"
              className="w-full bg-[#0b0f14] border border-[#1f2933] rounded px-3 py-2 font-mono text-sm text-[#e5e7eb] focus:outline-none focus:ring-2 focus:ring-[#38bdf8] resize-none min-h-[80px]"
              placeholder="Describe or ask about the image…"
              value={prompt}
              onChange={e => setPrompt(e.target.value)}
              onKeyDown={handlePromptKeyDown}
              disabled={processing}
              aria-label="Prompt"
            />
          </div>
          {/* Run Button - above output, minimal, rectangular, subtle glow on hover */}
          <button
            className={`w-full py-2 rounded border border-[#38bdf8] bg-[#1f2933] text-[#e5e7eb] font-mono font-semibold focus:outline-none focus:ring-2 focus:ring-[#38bdf8] transition-colors ${
              processing ? "opacity-60 cursor-not-allowed" : "hover:shadow-[0_0_8px_0_#38bdf8]"
            }`}
            onClick={handleRun}
            disabled={processing || !image || !prompt.trim()}
            tabIndex={0}
          >
            {processing ? "Running…" : "Run"}
          </button>
          {/* Output Panel - always visible, scrollable, terminal style */}
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="font-semibold text-base text-[#e5e7eb]">LLaVA 7B Output</span>
              <StatusBadge status={status} />
            </div>
            <div className="bg-[#0b0f14] border border-[#1f2933] rounded p-3 min-h-[200px] max-h-[60vh] overflow-y-auto font-mono text-sm text-[#e5e7eb] leading-tight whitespace-pre-wrap select-text" style={{fontVariantLigatures: 'none'}}>
              {error ? (
                <span className="text-[#f59e0b]">{error}</span>
              ) : output ? (
                output
              ) : (
                <span className="text-[#9ca3af]">No output yet.</span>
              )}
            </div>
          </div>
          {/* Disclaimer - always visible, muted warning color, small */}
          <div className="text-xs text-[#f59e0b] mt-2 text-center select-none">
            <strong>Disclaimer:</strong> This system provides informational analysis only. No medical diagnosis.
          </div>
        </section>
      </main>
    </div>
  );
}
