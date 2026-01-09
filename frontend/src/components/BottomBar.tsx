import { useEffect, useMemo, useRef, useState } from "react";
import { useCouncilStore } from "../store/councilStore";
import type { CouncilMode } from "../types";
import { defaultImageModels, useImageStore } from "../stores/imageStore";
import { useCameraStore } from "../stores/cameraStore";
import { uploadVisionImage } from "../services/vision";

const modes: Array<{ id: CouncilMode; label: string }> = [
  { id: "council", label: "Council" },
];

export function BottomBar() {
  const {
    mode,
    councilType,
    setCouncilType,
    setMode,
    sendUserMessage,
    regenerateLastPrompt,
    models,
    selectedModelId,
    webEnabled,
    toggleWeb,
    sessions,
    activeSessionId,
    messages,
    rag,
    deepReasoning,
    toggleDeepReasoning,
    errorMessage,
    setErrorMessage,
  } = useCouncilStore();
  const {
    enabled: imageMode,
    toggleEnabled: toggleImageMode,
    selectedModelTag: imageModelTag,
    setSelectedModelTag: setImageModelTag,
    preset: imagePreset,
    togglePreset: toggleImagePreset,
    generating: imageGenerating,
    progressText: imageProgressText,
    error: imageError,
    generateImage,
    mediaMode,
    setMediaMode,
    toggleMediaMode,
    videoGenerating,
    videoProgressText,
    videoError,
    generateVideo,
  } = useImageStore();

  // Defensive helper: set view safely using the internal store if the import is undefined
  function safeSetView(v: string) {
    try {
      // Prefer the local imported store when available, otherwise fall back to the global
      // store reference (set by `frontend/src/store/councilStore.ts` as `window.__PAKNA_STORE__`).
      const s: any = (globalThis as any).__PAKNA_STORE__ ?? (typeof useCouncilStore !== "undefined" ? useCouncilStore : null);
      if (!s) {
        // helpful debug message when store isn't available in this execution context
        // eslint-disable-next-line no-console
        console.warn('[Pakna][safeSetView] store not found');
        return;
      }
      const state = typeof s.getState === "function" ? s.getState() : s;
      if (typeof state?.setView === "function") {
        state.setView(v);
      }
    } catch (e) {
      // don't let UI clicks crash if store is temporarily unavailable
      // eslint-disable-next-line no-console
      console.error('[Pakna][safeSetView] failed to set view', e);
    }
  }

  // `imageMode` and `toggleImageMode` are provided by the store for backward compatibility
  const [text, setText] = useState("");
  const [imageDataUrl, setImageDataUrl] = useState<string | null>(null);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [voiceOn, setVoiceOn] = useState(false);
  const [micAvailable, setMicAvailable] = useState<boolean | null>(null);
  const [actionNote, setActionNote] = useState<string | null>(null);
  const actionNoteTimerRef = useRef<number | null>(null);
  const speechRef = useRef<SpeechRecognition | null>(null);
  const speechBaseTextRef = useRef<string>("");
  const voiceWantedRef = useRef<boolean>(false);

  const VISION_MODEL_TAG = "llava:7b";
  const VISION_PROMPT =
    "You will receive 5 snapshots captured from a live camera over about 1 second after motion was detected. " +
    "Compare the snapshots to infer what movement/event triggered the motion. " +
    "If no meaningful motion is visible across the snapshots, say that clearly.";

  const { enabled: cameraOn, toggleEnabled: toggleCameraOn } = useCameraStore();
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

        const sleep = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

        const runVisionDescribeOnce = async (
          frameDataUrls: string[],
          timeoutMs: number,
          timeoutLabel: string
        ): Promise<string> => {
          // Clear previous output for the new event.
          setCameraText("");

          const visionHeaders: Record<string,string> = { "Content-Type": "application/json" };
          const visionToken = (window as any).__PAKNA_STORE__?.getState?.()?.authToken;
          if (visionToken) visionHeaders.Authorization = `Bearer ${visionToken}`;
          const startRes = await fetch("/api/chat/stream/start/", {
            method: "POST",
            headers: visionHeaders,
            body: JSON.stringify({
              prompt: VISION_PROMPT,
              model: VISION_MODEL_TAG,
              images: frameDataUrls,
            }),
          });

          const startPayload = await startRes.json().catch(() => null);
          if (!startRes.ok || !startPayload?.id) {
            const details = startPayload?.details || startPayload?.error || `HTTP ${startRes.status}`;
            throw new Error(details);
          }

          return await new Promise<string>((resolve, reject) => {
            let full = "";
            const es = new EventSource(`/api/chat/stream/?id=${encodeURIComponent(startPayload.id)}`);
            esRef.current = es;

            // Vision models can be slow on cold start and with multiple frames.
            const timer = window.setTimeout(() => {
              try {
                es.close();
              } catch {
                // ignore
              }
              esRef.current = null;
              reject(new Error(timeoutLabel));
            }, timeoutMs);

            const cleanup = () => {
              window.clearTimeout(timer);
            };

            es.addEventListener("start", () => {
              setCameraText("");
            });

            es.addEventListener("token", (evt) => {
              try {
                const data = JSON.parse((evt as MessageEvent).data);
                const token: string = data?.token || "";
                if (!token) return;
                full += token;
                bufferAppend(token);
              } catch {
                // ignore
              }
            });

            es.addEventListener("end", (evt) => {
              try {
                const data = JSON.parse((evt as MessageEvent).data);
                const ok = Boolean(data?.ok);
                cleanup();
                es.close();
                esRef.current = null;
                if (!ok) {
                  reject(new Error(data?.error || "Vision stream failed"));
                  return;
                }
                resolve(full);
              } catch (e) {
                cleanup();
                es.close();
                esRef.current = null;
                reject(e);
              }
            });

            es.onerror = () => {
              cleanup();
              es.close();
              esRef.current = null;
              reject(new Error("Vision streaming connection failed"));
            };
          });
        };

        const runVisionDescribe = async (frameDataUrls: string[]): Promise<string> => {
          try {
            // Primary attempt: burst frames.
            return await runVisionDescribeOnce(
              frameDataUrls,
              90_000,
              "Timed out waiting for vision description from burst frames (model may be cold-starting)"
            );
          } catch (e) {
            const msg = e instanceof Error ? e.message : String(e);
            const last = frameDataUrls[frameDataUrls.length - 1];
            if (!last) throw e;

            // Fallback: retry with a single frame (much faster) if the burst timed out.
            if (msg.toLowerCase().includes("timed out")) {
              setCameraText("Retrying vision with a single snapshot for speed…\n\n");
              return await runVisionDescribeOnce(
                [last],
                120_000,
                "Timed out waiting for vision description (even with a single snapshot)"
              );
            }

            throw e;
          }
        };

        const runCameraPipeline = async (frameDataUrls: string[], councilFrameDataUrl: string) => {
          inflightRef.current = true;
          setCameraStatus("analyzing");
          setCameraError(null);

          const visionText = (await runVisionDescribe(frameDataUrls)).trim();
          if (!visionText) throw new Error("Vision model returned an empty description");

          // Stream the council decision into the main chat section.
          await useCouncilStore.getState().sendCameraMotionToCouncil(visionText, councilFrameDataUrl, {
            autoImage: imageMode
              ? { enabled: true, model: imageModelTag, preset: imagePreset }
              : { enabled: false },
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

            // Capture a short burst of frames (5 over ~1s) for better motion understanding.
            const captureFrame = () => {
              bigCtx.drawImage(v, 0, 0, bigW, bigH);
              return bigCanvas.toDataURL("image/jpeg", 0.65);
            };

            const frames: string[] = [captureFrame()];
            for (let i = 1; i < 5; i += 1) {
              await sleep(250);
              if (cancelled) break;
              if (!videoRef.current || videoRef.current.readyState < 2) break;
              frames.push(captureFrame());
            }

            const councilFrameDataUrl = frames[frames.length - 1] ?? frames[0];

            try {
              await runCameraPipeline(frames, councilFrameDataUrl);
              if (!cancelled) setCameraStatus("watching");
            } catch (e) {
              const msg = e instanceof Error ? e.message : String(e);
              if (!cancelled) {
                setCameraStatus("error");
                setCameraError(
                  msg +
                    `\n\nHint:\n- Ensure Ollama is running (macOS): brew services start ollama\n- Install the vision model: ollama pull ${VISION_MODEL_TAG}`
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

  const modeLabel = useMemo(() => {
    return "All models";
  }, []);

  const placeholder = useMemo(
    () => (mediaMode === "image" ? "Describe an image to generate…" : mediaMode === "video" ? "Describe a short video to generate…" : mode === "council" ? "Ask the council…" : "Ask the model…"),
    [mode, mediaMode]
  );

  const submitComposer = () => {
    if (mediaMode === "image") {
      void (async () => {
        try {
          let initImagePath: string | undefined;
          if (imageFile) {
            const up = await uploadVisionImage(imageFile);
            initImagePath = up.image_path;
          }
          await generateImage(text, {
            previewImageDataUrl: imageDataUrl ?? undefined,
            initImagePath,
          });
        } catch (e) {
          const msg = e instanceof Error ? e.message : String(e);
          setErrorMessage(msg || "Upload failed");
        }
      })();
      setText("");
      setImageDataUrl(null);
      setImageFile(null);
      return;
    }
    if (mediaMode === "video") {
      void generateVideo(text);
      setText("");
      return;
    }
    // Chat mode: keep the existing behavior (data URL) for now.
    // (If needed, we can later convert council vision to use imagePath too.)
    sendUserMessage(text, imageDataUrl ?? undefined);
    setText("");
    setImageDataUrl(null);
    setImageFile(null);
  };

  const lastUserText = useMemo(() => {
    const sessionMessages = messages.filter((m) => m.sessionId === activeSessionId);
    const lastUser = [...sessionMessages].reverse().find((m) => m.role === "user");
    return (lastUser?.text || "").trim();
  }, [messages, activeSessionId]);

  useEffect(() => {
    return () => {
      if (actionNoteTimerRef.current !== null) {
        window.clearTimeout(actionNoteTimerRef.current);
        actionNoteTimerRef.current = null;
      }
      try {
        speechRef.current?.stop();
      } catch {
        // ignore
      }
      voiceWantedRef.current = false;
      speechRef.current = null;
    };
  }, []);

  const showNote = (msg: string) => {
    setActionNote(msg);
    if (actionNoteTimerRef.current !== null) {
      window.clearTimeout(actionNoteTimerRef.current);
    }
    actionNoteTimerRef.current = window.setTimeout(() => {
      actionNoteTimerRef.current = null;
      setActionNote(null);
    }, 4500);
  };

  useEffect(() => {
    let mounted = true;
    (async () => {
      try {
        if (navigator.mediaDevices && typeof navigator.mediaDevices.enumerateDevices === "function") {
          const devs = await navigator.mediaDevices.enumerateDevices();
          const hasMic = devs.some((d) => d && d.kind === "audioinput");
          // Do NOT conclude "no mic" from device enumeration alone.
          // Many browsers (esp. macOS) hide audioinput until permission is granted.
          if (mounted) setMicAvailable(hasMic ? true : null);
          const update = async () => {
            try {
              const newDevs = await navigator.mediaDevices.enumerateDevices();
              const has = newDevs.some((d) => d && d.kind === "audioinput");
              if (mounted) setMicAvailable(has ? true : null);
            } catch {
              if (mounted) setMicAvailable(null);
            }
          };
          try {
            navigator.mediaDevices.addEventListener("devicechange", update);
          } catch {
            // ignore
          }
          // cleanup
          return () => {
            mounted = false;
            try {
              navigator.mediaDevices.removeEventListener("devicechange", update);
            } catch {
              // ignore
            }
          };
        } else {
          if (mounted) setMicAvailable(null);
        }
      } catch {
        if (mounted) setMicAvailable(null);
      }
    })();
    return () => {
      mounted = false;
    };
  }, []);

  const toggleVoice = async () => {
    const SR = (window.SpeechRecognition || window.webkitSpeechRecognition) as
      | (new () => SpeechRecognition)
      | undefined;

    if (!SR) {
      showNote("Voice is not supported in this browser. Try Chrome.");
      return;
    }

    // SpeechRecognition is typically restricted to secure contexts.
    // localhost is treated as secure by browsers.
    if (!window.isSecureContext) {
      showNote("Voice requires HTTPS (or localhost). Open the app on http://localhost or https://.");
      return;
    }

    if (speechRef.current) {
      voiceWantedRef.current = false;
      try {
        speechRef.current.stop();
      } catch {
        // ignore
      }
      speechRef.current = null;
      setVoiceOn(false);
      showNote("Voice stopped.");
      return;
    }

    voiceWantedRef.current = true;

    // Preflight mic permission so failures are explicit.
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        showNote("Microphone API not available in this browser.");
        voiceWantedRef.current = false;
        return;
      }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      for (const track of stream.getTracks()) track.stop();

      // Permission granted. Refresh device list so UI can accurately reflect mic presence.
      try {
        const devs = await navigator.mediaDevices.enumerateDevices?.();
        const hasMic = Array.isArray(devs) && devs.some((d) => d && d.kind === "audioinput");
        setMicAvailable(hasMic ? true : null);
      } catch {
        // ignore
      }
    } catch (e) {
      const anyErr = e as unknown as { name?: string; message?: string };
      const name = typeof anyErr?.name === "string" ? anyErr.name : "";

      if (name === "NotFoundError" || name === "DevicesNotFoundError") {
        setMicAvailable(false);
        showNote("No microphone found. Check input device settings.");
      } else if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        // Permission can be temporarily blocked; don't permanently mark as "no mic".
        setMicAvailable(null);
        showNote("Microphone permission denied/blocked. Allow mic access in the browser site settings.");
      } else if (name === "NotReadableError" || name === "TrackStartError") {
        setMicAvailable(null);
        showNote("Microphone is busy/unavailable (another app may be using it). Close other apps and retry.");
      } else {
        setMicAvailable(null);
        showNote("Could not access microphone. Check mic permission and system input settings.");
      }
      voiceWantedRef.current = false;
      return;
    }

    const rec = new SR();
    rec.continuous = true;
    rec.interimResults = true;
    speechBaseTextRef.current = text;

    rec.onresult = (evt: SpeechRecognitionEvent) => {
      let transcript = "";
      for (let i = evt.resultIndex; i < evt.results.length; i++) {
        const res = evt.results[i];
        const alt = res?.[0];
        if (!alt?.transcript) continue;
        transcript += alt.transcript;
        if (res.isFinal) transcript += " ";
      }

      const base = speechBaseTextRef.current;
      const merged = (base + (base && transcript ? " " : "") + transcript).trimStart();
      setText(merged);
    };

    rec.onerror = (evt) => {
      const anyEvt = evt as unknown as { error?: string; message?: string };
      const code = typeof anyEvt?.error === "string" ? anyEvt.error : "";
      const fatal = code === "not-allowed" || code === "service-not-allowed" || code === "audio-capture";
      if (fatal) voiceWantedRef.current = false;

      const msg =
        code === "not-allowed" || code === "service-not-allowed"
          ? "Mic permission blocked. Allow microphone access in browser site settings."
          : code === "audio-capture"
            ? "No microphone found. Check input device settings."
            : code === "no-speech"
              ? "No speech detected — still listening."
              : code
                ? `Voice error: ${code}`
                : "Voice error. Check mic permission.";

      // Avoid spamming on transient no-speech errors.
      if (code !== "no-speech") showNote(msg);
      try {
        rec.stop();
      } catch {
        // ignore
      }
    };

    rec.onend = () => {
      // Chrome can end recognition even when continuous=true.
      // If the user still wants voice on, restart automatically.
      if (voiceWantedRef.current) {
        try {
          rec.start();
          return;
        } catch {
          // fall through to fully stop
        }
      }

      speechRef.current = null;
      setVoiceOn(false);
    };

    speechRef.current = rec;
    setVoiceOn(true);
    try {
      rec.start();
      showNote("Listening… speak now.");
    } catch {
      voiceWantedRef.current = false;
      speechRef.current = null;
      setVoiceOn(false);
      showNote("Could not start voice. Check mic permission.");
    }
  };

  const toggleWebMode = () => {
    const next = !webEnabled;
    toggleWeb();
    showNote(next ? "Web answers ON (uses DuckDuckGo snippets)." : "Web answers OFF.");
  };

  const exportActiveSession = () => {
    const session = sessions.find((s) => s.id === activeSessionId) ?? null;
    const sessionMessages = messages.filter((m) => m.sessionId === activeSessionId);

    const lines: string[] = [];
    lines.push("Pakna Council — Export");
    lines.push(`ExportedAt: ${new Date().toISOString()}`);
    lines.push(`SessionId: ${session?.id ?? activeSessionId}`);
    lines.push(`SessionTitle: ${session?.title ?? ""}`);
    lines.push(`Mode: ${mode}`);
    lines.push(`SelectedModelId: ${selectedModelId}`);
    lines.push(`RAG: ${rag.enabled ? "enabled" : "disabled"}`);
    lines.push(`RAGDirectory: ${rag.directoryPath || ""}`);
    lines.push("---");

    for (const m of sessionMessages) {
      const role = m.role === "user" ? "User" : "Model";
      const tag = m.role === "model" ? `(${m.modelId ?? ""})` : "";
      const header = `[${m.createdAtIso}] ${role}${tag}`.trim();
      lines.push(header);
      lines.push(m.text || "");
      lines.push("");
    }

    const blob = new Blob([lines.join("\n")], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `pakna-council-${session?.id ?? activeSessionId}-${Date.now()}.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    showNote("Exported current session.");
  };

  return (
    <div className="border-t border-council-border bg-council-panel/60 px-5 py-2 backdrop-blur">
      <div className="mx-auto flex max-w-[1200px] flex-col gap-3">
        <div className="rounded-lg border border-council-border bg-black/20 px-3 py-2">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg,image/jpg"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (!file) return;
              setImageFile(file);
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

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              className="rounded-md border border-council-border px-2 py-1 text-[11px] text-council-muted hover:text-council-text"
              onClick={() => safeSetView("vision")}
              type="button"
            >
              Vision
            </button>

            <div className="mx-1 h-4 w-px bg-council-border" />

            <div className="flex items-center gap-1 rounded-md border border-council-border bg-black/20 p-0.5">
              <button
                type="button"
                className={
                  "rounded px-2 py-1 text-[11px] font-semibold " +
                  (mediaMode === "off" ? "bg-council-blue text-white" : "text-council-muted hover:text-council-text")
                }
                onClick={() => setMediaMode("off")}
                title="Chat"
              >
                Chat
              </button>
              <button
                type="button"
                className={
                  "rounded px-2 py-1 text-[11px] font-semibold " +
                  (mediaMode === "image" ? "bg-council-blue text-white" : "text-council-muted hover:text-council-text")
                }
                onClick={() => {
                  setMediaMode(mediaMode === "image" ? "off" : "image");
                  showNote(mediaMode !== "image" ? "Image generation ON" : "Image generation OFF");
                }}
                title="Image generation"
              >
                Image
              </button>
              <button
                type="button"
                className={
                  "rounded px-2 py-1 text-[11px] font-semibold " +
                  (mediaMode === "video" ? "bg-council-blue text-white" : "text-council-muted hover:text-council-text")
                }
                onClick={() => {
                  setMediaMode(mediaMode === "video" ? "off" : "video");
                  showNote(mediaMode !== "video" ? "Video generation ON" : "Video generation OFF");
                }}
                title="Video generation"
              >
                Video
              </button>
            </div>

            {mediaMode === "image" ? (
              <>
                <select
                  value={imageModelTag}
                  onChange={(e) => setImageModelTag(e.target.value)}
                  className="rounded-md border border-council-border bg-black/30 px-2 py-1 text-[11px] text-council-text"
                  title="Image model"
                >
                  {defaultImageModels.map((m) => (
                    <option key={m.id} value={m.tag}>
                      {m.label}
                    </option>
                  ))}
                </select>

                <button
                  className={
                    "rounded-md border px-2 py-1 text-[11px] font-semibold " +
                    (imagePreset === "quality"
                      ? "border-council-blue bg-council-blue/20 text-white"
                      : "border-council-border text-council-muted hover:text-council-text")
                  }
                  onClick={toggleImagePreset}
                  type="button"
                  title="Fast vs Quality"
                >
                  {imagePreset === "quality" ? "Quality" : "Fast"}
                </button>
              </>
            ) : null}

            <div className="mx-1 h-4 w-px bg-council-border" />

            <div className="flex items-center gap-1 rounded-md border border-council-border bg-black/20 p-0.5">
              <button
                type="button"
                className={
                  "rounded px-2 py-1 text-[11px] font-semibold " +
                  (councilType === "general" ? "bg-council-blue text-white" : "text-council-muted hover:text-council-text")
                }
                onClick={() => void setCouncilType("general")}
              >
                General
              </button>
              <button
                type="button"
                className={
                  "rounded px-2 py-1 text-[11px] font-semibold " +
                  (councilType === "math" ? "bg-council-blue text-white" : "text-council-muted hover:text-council-text")
                }
                onClick={() => void setCouncilType("math")}
              >
                Math
              </button>
            </div>

            {councilType === "math" ? (
              <button
                className={
                  "rounded-md border px-2 py-1 text-[11px] font-semibold " +
                  (deepReasoning.enabled
                    ? "border-council-blue bg-council-blue/20 text-white"
                    : "border-council-border text-council-muted hover:text-council-text")
                }
                onClick={() => toggleDeepReasoning()}
                type="button"
                title="Deep reasoning"
              >
                Deep
              </button>
            ) : null}

            <div className="flex-1" />

            <button
              className="rounded-md border border-council-border px-2 py-1 text-[11px] text-council-muted hover:text-council-text"
              onClick={regenerateLastPrompt}
              type="button"
            >
              Regenerate
            </button>
            <button
              className="rounded-md border border-council-border px-2 py-1 text-[11px] text-council-muted hover:text-council-text"
              type="button"
              onClick={() => safeSetView("vlm")}
            >
              VLM
            </button>
            <button
              className="rounded-md border border-council-border px-2 py-1 text-[11px] text-council-muted opacity-60 cursor-not-allowed"
              onClick={() => {
                // Clear placeholder (not requested to implement behavior yet)
              }}
              disabled
              title="Clear is not implemented yet"
              type="button"
            >
              Clear
            </button>
          </div>
        </div>

        {actionNote ? <div className="text-xs text-council-muted">{actionNote}</div> : null}
        {mediaMode === "image" && (imageError || imageProgressText) ? (
          <div className="text-xs text-council-muted">
            {imageError ? <span className="text-council-red">{imageError}</span> : imageProgressText}
          </div>
        ) : null}
        {mediaMode === "video" && (videoError || videoProgressText) ? (
          <div className="text-xs text-council-muted">
            {videoError ? <span className="text-council-red">{videoError}</span> : videoProgressText}
          </div>
        ) : null}

        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            submitComposer();
          }}
        >
          <div className="flex items-center gap-1">
            <button
              type="button"
              aria-label={voiceOn ? "Voice listening" : "Voice"}
              title={
                micAvailable === false
                  ? "No microphone detected. Check browser/OS mic permissions."
                  : voiceOn
                    ? "Voice listening"
                    : "Voice"
              }
              disabled={micAvailable === false}
              onClick={() => {
                toggleVoice();
              }}
              className={
                "inline-flex h-9 w-9 items-center justify-center rounded-md border text-council-muted transition-colors " +
                (micAvailable === false
                  ? "border-council-border opacity-50 cursor-not-allowed"
                  : voiceOn
                    ? "border-council-blue bg-council-blue/20 text-white"
                    : "border-council-border hover:text-council-text")
              }
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 14a3 3 0 003-3V6a3 3 0 10-6 0v5a3 3 0 003 3z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M19 11a7 7 0 01-14 0" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 19v3" />
              </svg>
            </button>

            <button
              type="button"
              aria-label={webEnabled ? "Web on" : "Web"}
              title={webEnabled ? "Web answers on" : "Web answers off"}
              onClick={() => {
                toggleWebMode();
              }}
              className={
                "inline-flex h-9 w-9 items-center justify-center rounded-md border transition-colors " +
                (webEnabled
                  ? "border-council-blue bg-council-blue/20 text-white"
                  : "border-council-border text-council-muted hover:text-council-text")
              }
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 21c4.97 0 9-4.03 9-9s-4.03-9-9-9-9 4.03-9 9 4.03 9 9 9z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M3.6 9h16.8" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M3.6 15h16.8" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 3c2.5 2.7 3.8 6 3.8 9S14.5 18.3 12 21c-2.5-2.7-3.8-6-3.8-9S9.5 5.7 12 3z" />
              </svg>
            </button>

            <button
              type="button"
              aria-label={cameraOn ? "Camera on" : "Camera"}
              title={cameraOn ? "Camera on" : "Camera off"}
              onClick={toggleCameraOn}
              className={
                "inline-flex h-9 w-9 items-center justify-center rounded-md border transition-colors " +
                (cameraOn
                  ? "border-council-blue bg-council-blue/20 text-white"
                  : "border-council-border text-council-muted hover:text-council-text")
              }
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 7h4l2-2h4l2 2h2a2 2 0 012 2v8a2 2 0 01-2 2H4a2 2 0 01-2-2V9a2 2 0 012-2z" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 17a3 3 0 100-6 3 3 0 000 6z" />
              </svg>
            </button>

            {mediaMode === "off" ? (
              <button
                type="button"
                aria-label="Attach"
                title="Attach an image"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-council-border text-council-muted hover:text-council-text transition-colors"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M21 12.5l-8.5 8.5a5 5 0 01-7.07-7.07l9.19-9.19a3.5 3.5 0 114.95 4.95L9.5 18.72a2 2 0 11-2.83-2.83L15 7.56" />
                </svg>
              </button>
            ) : mediaMode === "image" ? (
              <button
                type="button"
                aria-label="Attach"
                title="Attach an image to modify"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-council-border text-council-muted hover:text-council-text transition-colors"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M21 12.5l-8.5 8.5a5 5 0 01-7.07-7.07l9.19-9.19a3.5 3.5 0 114.95 4.95L9.5 18.72a2 2 0 11-2.83-2.83L15 7.56" />
                </svg>
              </button>
            ) : null}
          </div>

          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Enter") return;
              // Shift+Enter inserts a newline.
              if (e.shiftKey) return;
              // Enter submits.
              e.preventDefault();
              submitComposer();
            }}
            placeholder={placeholder}
            rows={1}
            className="flex-1 resize-none rounded-lg border border-council-border bg-black/30 px-3 py-2 text-sm"
          />

          <div className="flex items-center gap-1">
            <button
              type="button"
              aria-label="Export"
              title="Export session"
              onClick={() => {
                exportActiveSession();
              }}
              className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-council-border text-council-muted hover:text-council-text transition-colors"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M12 3v10" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M8 9l4 4 4-4" />
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 17v3h16v-3" />
              </svg>
            </button>

          <button
            type="submit"
            className="rounded-lg bg-council-blue px-4 py-2 text-sm font-semibold text-white"
            disabled={(mediaMode === "image" && imageGenerating) || (mediaMode === "video" && videoGenerating)}
          >
            {mediaMode === "image"
              ? (imageGenerating ? "Generating…" : "Generate")
              : mediaMode === "video"
                ? (videoGenerating ? "Generating…" : "Generate")
                : "Send"}
          </button>
                  </div>
        </form>

        {(mediaMode === "off" || mediaMode === "image") && imageDataUrl ? (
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
          <details
            className="rounded-lg border border-council-border bg-black/20 px-3 py-2"
            open={cameraStatus === "analyzing" || cameraStatus === "error"}
          >
            <summary className="cursor-pointer select-none text-xs text-council-muted">
              Live camera: {cameraStatus === "watching" ? "Watching for motion" : cameraStatus === "analyzing" ? "Motion detected — analyzing" : cameraStatus}
            </summary>

            <div className="mt-2 flex flex-col gap-2">
              <div className="flex items-center justify-between gap-3">
                <div className="text-[11px] font-mono text-council-muted">Model: {VISION_MODEL_TAG}</div>
              </div>

              <div className="flex items-start gap-3">
                <video
                  ref={videoRef}
                  className="h-20 w-36 rounded-md border border-council-border bg-black object-cover"
                  muted
                  playsInline
                />

                <div className="flex-1 whitespace-pre-wrap rounded-md border border-council-border bg-black/25 p-2 font-mono text-[12px] leading-relaxed">
                  {cameraError ? (
                    <span className="text-council-red">{cameraError}</span>
                  ) : cameraText.trim().length ? (
                    cameraText
                  ) : (
                    <span className="text-council-muted">
                      {cameraStatus === "watching"
                        ? "No motion detected yet."
                        : cameraStatus === "analyzing"
                          ? "Generating vision summary from a snapshot, then sending to council (decision appears in chat)…"
                          : ""}
                    </span>
                  )}
                </div>
              </div>
            </div>
          </details>
        ) : null}
      </div>
    </div>
  );
}
