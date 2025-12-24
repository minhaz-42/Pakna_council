import { useEffect, useMemo, useRef, useState } from "react";
import { useCouncilStore } from "../store/councilStore";
import type { CouncilMode } from "../types";

const modes: Array<{ id: CouncilMode; label: string }> = [
  { id: "research", label: "Research" },
  { id: "council", label: "Council" },
  { id: "custom", label: "Custom" },
];

export function BottomBar() {
  const { mode, setMode, sendUserMessage, regenerateLastPrompt, models, selectedModelId } = useCouncilStore();
  const [text, setText] = useState("");
  const [imageDataUrl, setImageDataUrl] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const VISION_MODEL_TAG = "llava:7b";
  const VISION_PROMPT = "Describe what is happening in this live camera feed. Focus on changes and motion.";

  const [cameraOn, setCameraOn] = useState(false);
  const [cameraText, setCameraText] = useState("");
  const [cameraStatus, setCameraStatus] = useState<"idle" | "watching" | "analyzing" | "error">("idle");
  const [cameraError, setCameraError] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const tickerRef = useRef<number | null>(null);
  const prevFrameRef = useRef<Uint8ClampedArray | null>(null);
  const lastTriggerMsRef = useRef<number>(0);
  const inflightRef = useRef<boolean>(false);
  const esRef = useRef<EventSource | null>(null);
  const appendBufRef = useRef<string>("");
  const rafRef = useRef<number | null>(null);

  const flushAppend = () => {
    rafRef.current = null;
    const chunk = appendBufRef.current;
    if (!chunk) return;
    appendBufRef.current = "";
    setCameraText((t) => t + chunk);
  };

  const bufferAppend = (chunk: string) => {
    if (!chunk) return;
    appendBufRef.current += chunk;
    if (rafRef.current === null) rafRef.current = requestAnimationFrame(flushAppend);
  };

  const stopCamera = () => {
    if (tickerRef.current !== null) {
      window.clearInterval(tickerRef.current);
      tickerRef.current = null;
    }
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    inflightRef.current = false;
    prevFrameRef.current = null;

    if (mediaStreamRef.current) {
      for (const track of mediaStreamRef.current.getTracks()) track.stop();
      mediaStreamRef.current = null;
    }

    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraStatus("idle");
  };

  useEffect(() => {
    if (!cameraOn) {
      stopCamera();
      setCameraError(null);
      return;
    }

    let cancelled = false;

    (async () => {
      try {
        setCameraError(null);
        setCameraStatus("watching");

        const stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 640 }, height: { ideal: 360 } },
          audio: false,
        });
        if (cancelled) {
          for (const track of stream.getTracks()) track.stop();
          return;
        }

        mediaStreamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => undefined);
        }

        const smallW = 96;
        const smallH = 54;
        const bigW = 320;
        const bigH = 180;
        const motionThreshold = 14; // mean absolute diff (0-255)
        const minGapMs = 2000;

        const smallCanvas = document.createElement("canvas");
        smallCanvas.width = smallW;
        smallCanvas.height = smallH;
        const smallCtx = smallCanvas.getContext("2d", { willReadFrequently: true });
        if (!smallCtx) throw new Error("Canvas not supported");

        const bigCanvas = document.createElement("canvas");
        bigCanvas.width = bigW;
        bigCanvas.height = bigH;
        const bigCtx = bigCanvas.getContext("2d");
        if (!bigCtx) throw new Error("Canvas not supported");

        const startVisionStream = async (frameDataUrl: string) => {
          inflightRef.current = true;
          setCameraStatus("analyzing");
          setCameraError(null);

          // Start a new stream per motion event.
          const startRes = await fetch("/api/chat/stream/start/", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              prompt: VISION_PROMPT,
              model: VISION_MODEL_TAG,
              image: frameDataUrl,
            }),
          });

          const startPayload = await startRes.json().catch(() => null);
          if (!startRes.ok || !startPayload?.id) {
            const details = startPayload?.details || startPayload?.error || `HTTP ${startRes.status}`;
            throw new Error(details);
          }

          // Clear previous narration for the new event.
          setCameraText("");

          await new Promise<void>((resolve, reject) => {
            const es = new EventSource(`/api/chat/stream/?id=${encodeURIComponent(startPayload.id)}`);
            esRef.current = es;

            es.addEventListener("token", (evt) => {
              try {
                const data = JSON.parse((evt as MessageEvent).data);
                const token: string = data?.token || "";
                if (token) bufferAppend(token);
              } catch {
                // ignore
              }
            });

            es.addEventListener("end", (evt) => {
              try {
                const data = JSON.parse((evt as MessageEvent).data);
                const ok = Boolean(data?.ok);
                es.close();
                esRef.current = null;
                if (!ok) {
                  reject(new Error(data?.error || "Vision stream failed"));
                  return;
                }
                resolve();
              } catch (e) {
                es.close();
                esRef.current = null;
                reject(e);
              }
            });

            es.onerror = () => {
              es.close();
              esRef.current = null;
              reject(new Error("Streaming connection failed"));
            };
          });
        };

        tickerRef.current = window.setInterval(async () => {
          if (cancelled) return;
          const v = videoRef.current;
          if (!v || v.readyState < 2) return;
          if (inflightRef.current) return;

          try {
            smallCtx.drawImage(v, 0, 0, smallW, smallH);
            const img = smallCtx.getImageData(0, 0, smallW, smallH);
            const cur = img.data;
            const prev = prevFrameRef.current;
            prevFrameRef.current = cur.slice();

            if (!prev) return;

            // Sample every 4th pixel for speed.
            let sum = 0;
            let samples = 0;
            for (let i = 0; i < cur.length; i += 16) {
              const dr = Math.abs(cur[i] - prev[i]);
              const dg = Math.abs(cur[i + 1] - prev[i + 1]);
              const db = Math.abs(cur[i + 2] - prev[i + 2]);
              sum += (dr + dg + db) / 3;
              samples += 1;
            }

            const mean = samples ? sum / samples : 0;
            const now = Date.now();
            if (mean < motionThreshold) return;
            if (now - lastTriggerMsRef.current < minGapMs) return;

            lastTriggerMsRef.current = now;

            // Capture a higher-quality frame for the vision model.
            bigCtx.drawImage(v, 0, 0, bigW, bigH);
            const frameDataUrl = bigCanvas.toDataURL("image/jpeg", 0.65);

            try {
              await startVisionStream(frameDataUrl);
              if (!cancelled) setCameraStatus("watching");
            } catch (e) {
              const msg = e instanceof Error ? e.message : String(e);
              if (!cancelled) {
                setCameraStatus("error");
                setCameraError(
                  msg +
                    `\n\nHint: install a vision model in Ollama (example):\n- ollama pull ${VISION_MODEL_TAG}`
                );
              }
            } finally {
              inflightRef.current = false;
            }
          } catch {
            // ignore
          }
        }, 300);
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e);
        setCameraStatus("error");
        setCameraError(msg);
      }
    })();

    return () => {
      cancelled = true;
      stopCamera();
    };
  }, [cameraOn]);

  const selectedModelName = useMemo(
    () => models.find((m) => m.id === selectedModelId)?.name ?? models[0]?.name ?? "Model",
    [models, selectedModelId]
  );

  const placeholder = useMemo(
    () => (mode === "council" ? "Ask the council…" : "Ask the model…"),
    [mode]
  );

  return (
    <div className="border-t border-council-border bg-council-panel/60 px-5 py-4 backdrop-blur">
      <div className="mx-auto flex max-w-[1200px] flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-council-border bg-black/20 px-3 py-2 font-mono text-[11px] text-council-muted">
          <div>Module on 8900-8010</div>
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-council-amber">Check: {selectedModelName} &lt;{new Date().toLocaleTimeString()}&gt;</span>
            <span>Processing results</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => {
              // Voice input placeholder
            }}
          >
            Voice
          </button>
          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => {
              // Web toggle placeholder
            }}
          >
            Web
          </button>

          <div className="mx-2 h-5 w-px bg-council-border" />

          <div className="flex items-center gap-2">
            {modes.map((m) => {
              const active = mode === m.id;
              return (
                <button
                  key={m.id}
                  onClick={() => setMode(m.id)}
                  className={
                    "rounded-md px-3 py-1 text-xs font-semibold " +
                    (active
                      ? "bg-council-blue text-white"
                      : "border border-council-border text-council-muted hover:text-council-text")
                  }
                >
                  {m.label}
                </button>
              );
            })}
          </div>

          <div className="flex-1" />

          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={regenerateLastPrompt}
          >
            Regenerate
          </button>

          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg,image/jpg"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (!file) return;
              const reader = new FileReader();
              reader.onload = () => {
                const result = typeof reader.result === "string" ? reader.result : null;
                setImageDataUrl(result);
              };
              reader.readAsDataURL(file);
              // allow selecting the same file again
              e.currentTarget.value = "";
            }}
          />

          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => fileInputRef.current?.click()}
          >
            Image
          </button>

          <button
            className={
              "rounded-md border px-3 py-1 text-xs " +
              (cameraOn
                ? "border-council-blue bg-council-blue/20 text-white"
                : "border-council-border text-council-muted hover:text-council-text")
            }
            onClick={() => setCameraOn((v) => !v)}
            type="button"
          >
            Camera
          </button>
          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => {
              // Export placeholder
            }}
          >
            Export
          </button>
          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => {
              // Clear placeholder (not requested to implement behavior yet)
            }}
          >
            Clear
          </button>
        </div>

        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            sendUserMessage(text, imageDataUrl ?? undefined);
            setText("");
            setImageDataUrl(null);
          }}
        >
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={placeholder}
            className="flex-1 rounded-lg border border-council-border bg-black/30 px-4 py-3 text-sm"
          />
          <button
            type="submit"
            className="rounded-lg bg-council-blue px-4 py-3 text-sm font-semibold text-white"
          >
            Send
          </button>
        </form>

        {imageDataUrl ? (
          <div className="flex items-center justify-between gap-3 rounded-lg border border-council-border bg-black/20 px-3 py-2">
            <div className="flex items-center gap-3">
              <img
                src={imageDataUrl}
                alt="Selected"
                className="h-12 w-12 rounded-md border border-council-border object-cover"
              />
              <div className="text-xs text-council-muted">Image attached</div>
            </div>
            <button
              className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
              onClick={() => setImageDataUrl(null)}
              type="button"
            >
              Remove
            </button>
          </div>
        ) : null}

        {cameraOn ? (
          <div className="flex flex-col gap-2 rounded-lg border border-council-border bg-black/20 px-3 py-2">
            <div className="flex items-center justify-between gap-3">
              <div className="text-xs text-council-muted">
                Live camera: {cameraStatus === "watching" ? "Watching for motion" : cameraStatus}
              </div>
              <div className="text-[11px] font-mono text-council-muted">Model: {VISION_MODEL_TAG}</div>
            </div>

            <div className="flex items-start gap-3">
              <video
                ref={videoRef}
                className="h-24 w-40 rounded-md border border-council-border bg-black object-cover"
                muted
                playsInline
              />

              <div className="flex-1 whitespace-pre-wrap rounded-md border border-council-border bg-black/25 p-2 font-mono text-[12px] leading-relaxed">
                {cameraError ? (
                  <span className="text-council-red">{cameraError}</span>
                ) : cameraText.trim().length ? (
                  cameraText
                ) : (
                  <span className="text-council-muted">No motion detected yet.</span>
                )}
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
