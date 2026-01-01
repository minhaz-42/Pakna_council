import { create } from "zustand";

import { useCouncilStore } from "../store/councilStore";
import type { ChatMessage } from "../types";
import {
  openImageGenerationStream,
  startImageGeneration,
  type ImageGenerateStartRequest,
  type ImageStreamErrorEvent,
  type ImageStreamImageEvent,
  type ImageStreamProgressEvent,
} from "../services/ollama";

function nowIso(): string {
  return new Date().toISOString();
}

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(16).slice(2)}-${Date.now()}`;
}

function looksLikeBadRefinedPrompt(s: string): boolean {
  const t = (s || "").trim();
  if (!t) return true;
  // Heuristic: some small models respond with a file-type description instead of a prompt.
  const upper = t.toUpperCase();
  if (upper.startsWith("PNG") || upper.includes("PORTABLE NETWORK GRAPHICS")) return true;
  if (t.includes("MB)")) return true;
  if (t.toLowerCase().startsWith("prompt:")) return true;
  return false;
}

function normalizeRefinedPrompt(s: string): string {
  let out = (s || "").trim();
  if (!out) return out;
  if (out.toLowerCase().startsWith("prompt:")) out = out.slice("prompt:".length).trim();
  // Strip wrapping quotes that some models add.
  if ((out.startsWith('"') && out.endsWith('"')) || (out.startsWith("'") && out.endsWith("'"))) {
    out = out.slice(1, -1).trim();
  }
  return out;
}

export const defaultImageModels: Array<{ id: string; label: string; tag: string }> = [
  { id: "sd", label: "Stable Diffusion", tag: "stable-diffusion:latest" },
  { id: "sdxl", label: "Stable Diffusion XL", tag: "stable-diffusion:xl" },
  { id: "zimg", label: "Z-Image-Turbo", tag: "z-image-turbo" },
  { id: "ovis", label: "Ovis-Image-7B", tag: "ovis-image-7b" },
  { id: "imgc", label: "Image Council (3 models)", tag: "image-council:default" },
];

type ImageState = {
  enabled: boolean;
  selectedModelTag: string;
  preset: "fast" | "quality";
  generating: boolean;
  progressText: string | null;
  error: string | null;
  
  // unified media mode: 'off' | 'image' | 'video'
  mediaMode: "off" | "image" | "video";
  setMediaMode: (m: "off" | "image" | "video") => void;
  toggleMediaMode: () => void;
  
  // video-specific state
  videoGenerating: boolean;
  videoProgressText: string | null;
  videoError: string | null;
  generateVideo: (prompt: string) => Promise<void>;

  setEnabled: (v: boolean) => void;
  toggleEnabled: () => void;
  setSelectedModelTag: (tag: string) => void;
  setPreset: (preset: "fast" | "quality") => void;
  togglePreset: () => void;
  generateImage: (
    prompt: string,
    opts?: {
      previewImageDataUrl?: string;
      initImageDataUrl?: string;
      initImagePath?: string;
      denoisingStrength?: number;
    }
  ) => Promise<void>;
};

export const useImageStore = create<ImageState>((set, get) => ({
  enabled: false,
  selectedModelTag: defaultImageModels[0]?.tag ?? "flux",
  preset: "fast",
  generating: false,
  progressText: null,
  error: null,
  mediaMode: "off",
  setMediaMode: (m) => set({ mediaMode: m }),
  toggleMediaMode: () => set((s) => ({ mediaMode: s.mediaMode === "image" ? "video" : s.mediaMode === "video" ? "off" : "image" })),
  
  videoGenerating: false,
  videoProgressText: null,
  videoError: null,

  setEnabled: (v) => set({ enabled: v }),
  toggleEnabled: () => set((s) => ({ enabled: !s.enabled })),
  setSelectedModelTag: (tag) => set({ selectedModelTag: tag }),
  setPreset: (preset) => set({ preset }),
  togglePreset: () => set((s) => ({ preset: s.preset === "quality" ? "fast" : "quality" })),

  generateImage: async (rawPrompt, opts) => {
    const prompt = (rawPrompt || "").trim();
    if (!prompt) {
      set({ error: "Prompt is required", progressText: null });
      return;
    }

    const previewImg = (opts?.previewImageDataUrl || "").trim();
    const initImg = (opts?.initImageDataUrl || "").trim();
    const initPath = (opts?.initImagePath || "").trim();
    const hasInit = Boolean(initImg || initPath);

    const council = useCouncilStore.getState();
    const sessionId = council.activeSessionId;
    const modelTag = get().selectedModelTag;
    const preset = get().preset;

    const userMessage: ChatMessage = {
      id: uid("m"),
      sessionId,
      role: "user",
      createdAtIso: nowIso(),
      text: prompt,
      ...(previewImg ? { imageDataUrl: previewImg, contentType: "image" as const } : {}),
    };

    const imageMessageId = uid("img");
    const placeholder: ChatMessage = {
      id: imageMessageId,
      sessionId,
      role: "model",
      modelId: "image_gen",
      createdAtIso: nowIso(),
      text: hasInit ? `Modifying image with ${modelTag}…` : `Generating image with ${modelTag}…`,
      contentType: "image",
    };

    useCouncilStore.setState((s) => ({ messages: [...s.messages, userMessage, placeholder] }));

    set({ generating: true, error: null, progressText: "Starting…" });

    let es: EventSource | null = null;

    const refinePromptWithCouncil = async (basePrompt: string): Promise<string> => {
      updatePlaceholder({ text: `Council refining prompt…\nModel: ${modelTag}` });
      set({ progressText: "Council refining prompt…" });

      // Run refinement through the main council store so each model card streams its own refined prompt.
      const refined = await useCouncilStore.getState().refinePromptForImage(basePrompt);
      const out = normalizeRefinedPrompt(refined);
      if (!out) throw new Error("Council returned an empty refined prompt");
      if (looksLikeBadRefinedPrompt(out)) throw new Error("Council returned an invalid refined prompt");
      return out;
    };

    const updatePlaceholder = (patch: Partial<ChatMessage>) => {
      useCouncilStore.setState((s) => ({
        messages: s.messages.map((m) => (m.id === imageMessageId ? { ...m, ...patch } : m)),
      }));
    };

    try {
      const councilMode = useCouncilStore.getState().mode === "council";
      const finalPrompt = councilMode
        ? await refinePromptWithCouncil(prompt).catch((err) => {
            const msg = err instanceof Error ? err.message : "Council prompt refinement failed";
            updatePlaceholder({ text: `Council refine failed; using original prompt.\n${msg}` });
            set({ progressText: "Council refine failed; using original prompt" });
            return prompt;
          })
        : prompt;

      updatePlaceholder({
        text: councilMode
          ? `${hasInit ? "Modifying" : "Generating"} image with ${modelTag}…\n(Using council-refined prompt)`
          : `${hasInit ? "Modifying" : "Generating"} image with ${modelTag}…`,
      });
      set({ progressText: hasInit ? "Starting image modification…" : "Starting image generation…" });

      const req: ImageGenerateStartRequest = {
        model: modelTag,
        prompt: finalPrompt,
        ...(initImg ? { initImageDataUrl: initImg } : {}),
        ...(initPath ? { initImagePath: initPath } : {}),
        ...(typeof opts?.denoisingStrength === "number" ? { denoisingStrength: opts.denoisingStrength } : {}),
        preset,
        timeoutMs: 600_000,
      };

      const start = await startImageGeneration(req);
      es = openImageGenerationStream(start.id);

      await new Promise<void>((resolve, reject) => {
        let gotImage = false;

        es!.addEventListener("start", () => {
          set({ progressText: "Generating…" });
        });

        es!.addEventListener("progress", (evt) => {
          try {
            const data = JSON.parse((evt as MessageEvent).data) as ImageStreamProgressEvent;
            const status = data?.status || "progress";
            const pct = typeof data?.pct === "number" ? Math.round(data.pct * 100) : null;
            const msg = pct !== null ? `${status} (${pct}%)` : status;
            set({ progressText: msg });
            updatePlaceholder({ text: `Generating image with ${modelTag}…\n${msg}` });
          } catch {
            // ignore
          }
        });

        es!.addEventListener("image", (evt) => {
          try {
            const data = JSON.parse((evt as MessageEvent).data) as ImageStreamImageEvent;
            if (!data?.dataUrl) return;
            gotImage = true;
            updatePlaceholder({ imageDataUrl: data.dataUrl, text: `Generated with ${modelTag}` });
          } catch {
            // ignore
          }
        });

        es!.addEventListener("image_error", (evt) => {
          try {
            const data = JSON.parse((evt as MessageEvent).data) as ImageStreamErrorEvent;
            const msg = data?.error || "Image generation failed";
            set({ error: msg, progressText: null });
            const hint = (data as any)?.hint as string | undefined;
            const details = (data as any)?.details as string | undefined;
            const autostartError = (data as any)?.autostartError as string | undefined;
            const autostart = (data as any)?.autostart as any;
            const autostartReason = typeof autostart?.reason === "string" ? autostart.reason : "";
            const autostartHint = typeof autostart?.hint === "string" ? autostart.hint : "";
            const extra = [hint, details].filter((x) => typeof x === "string" && x.trim().length).join("\n");
            const more = [
              extra,
              autostartError ? `Autostart error: ${autostartError}` : "",
              autostartReason ? `Autostart reason: ${autostartReason}` : "",
              autostartHint ? `Autostart hint: ${autostartHint}` : "",
            ]
              .filter((x) => typeof x === "string" && x.trim().length)
              .join("\n");
            updatePlaceholder({ text: more ? `Error: ${msg}\n${more}` : `Error: ${msg}` });
          } catch {
            set({ error: "Image generation failed", progressText: null });
            updatePlaceholder({ text: "Error: Image generation failed" });
          }
        });

        es!.addEventListener("end", (evt) => {
          try {
            const data = JSON.parse((evt as MessageEvent).data);
            const ok = Boolean(data?.ok);
            es!.close();
            es = null;
            set({ generating: false, progressText: null });
            if (!ok) {
              if (!gotImage) updatePlaceholder({ text: "Image generation ended without an image." });
              reject(new Error(data?.error || "Image generation failed"));
              return;
            }
            resolve();
          } catch (e) {
            try { es!.close(); } catch {}
            es = null;
            set({ generating: false, progressText: null });
            reject(e);
          }
        });

        es!.onerror = () => {
          try {
            es!.close();
          } catch {
            // ignore
          }
          es = null;
          set({ generating: false, progressText: null, error: "Image stream connection failed" });
          updatePlaceholder({ text: "Error: Image stream connection failed" });
          reject(new Error("Image stream connection failed"));
        };
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Image generation failed";
      // Preserve any more specific error already set by the image_error SSE event.
      set((s) => ({ generating: false, error: s.error || msg, progressText: null }));
      updatePlaceholder({ text: `Error: ${msg}` });
    } finally {
      try {
        es?.close();
      } catch {
        // ignore
      }
    }
  },
  generateVideo: async (rawPrompt) => {
    const prompt = (rawPrompt || "").trim();
    if (!prompt) {
      set({ videoError: "Prompt is required", videoProgressText: null });
      return;
    }

    console.log("[Video] Starting video generation with prompt:", prompt);
    const council = useCouncilStore.getState();
    const sessionId = council.activeSessionId;

    const videoMessageId = uid("vid");
    const placeholder: ChatMessage = {
      id: videoMessageId,
      sessionId,
      role: "model",
      modelId: "video_gen",
      createdAtIso: nowIso(),
      text: `Generating short video…`,
      contentType: "video",
    };

    // Do NOT add a `user` role message to the council — video generation is driven
    // directly from the prompt and should not trigger the council flow.
    useCouncilStore.setState((s) => ({ messages: [...s.messages, placeholder] }));

    set({ videoGenerating: true, videoError: null, videoProgressText: "Starting…" });

    let es: EventSource | null = null;
    let pollId: number | null = null;
    try {
      // Start job on backend
      const mod = await import("../services/ollama");
      console.log("[Video] Calling startVideoGeneration...");
      const start = await mod.startVideoGeneration({ prompt, timeoutMs: 600_000 });
      console.log("[Video] Got job_id:", start.job_id);
      console.log("[Video] Opening EventSource stream...");
      es = mod.openVideoGenerationStream(start.job_id);
      console.log("[Video] EventSource created:", es?.url);

      await new Promise<void>((resolve, reject) => {
        let isResolved = false;
        // Polling fallback: periodically check job status in case SSE fails to deliver.
        const startStatusPoll = () => {
          try {
            const backendBase = (import.meta as any).env?.VITE_API_BASE;
            pollId = window.setInterval(async () => {
              if (isResolved) {
                if (pollId !== null) {
                  clearInterval(pollId);
                }
                return;
              }
              try {
                const statusUrl = backendBase
                  ? `${backendBase}/api/video/status/?id=${encodeURIComponent(start.job_id)}`
                  : `/api/video/status/?id=${encodeURIComponent(start.job_id)}`;
                const r = await fetch(statusUrl);
                if (!r.ok) return;
                const j = await r.json();
                if (j.status === "complete" && j.result_url) {
                  let url = j.result_url;
                  if (backendBase && typeof url === "string" && url.startsWith("/media/")) {
                    url = backendBase.replace(/\/+$/u, "") + url;
                  }
                  useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Generated video`, resultUrl: url } : m)) }));
                  isResolved = true;
                  try { es!.close(); } catch {}
                  if (pollId !== null) clearInterval(pollId);
                  resolve();
                } else if (j.status === "failed") {
                  const msg = j.error || "Video generation failed";
                  set({ videoError: msg, videoProgressText: null });
                  useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Error: ${msg}` } : m)) }));
                  try { es!.close(); } catch {}
                  if (pollId !== null) clearInterval(pollId);
                  set({ videoGenerating: false });
                  reject(new Error(msg));
                }
              } catch (err) {
                // ignore network errors; we'll try again
              }
            }, 700);
          } catch (e) {
            // ignore
          }
        };
        startStatusPoll();

        es!.addEventListener("start", () => {
          set({ videoProgressText: "Running…" });
        });

        es!.addEventListener("progress", (evt) => {
          try {
            const data = JSON.parse((evt as MessageEvent).data || "{}");
            console.log("[Video] Progress event:", data);
            // Support different backends: some publish `pct` (0..1), others `percent` (0..100).
            let rawPct: number | null = null;
            if (typeof data?.pct === "number") rawPct = data.pct;
            else if (typeof data?.percent === "number") rawPct = data.percent;

            let pct: number | null = null;
            if (rawPct !== null) {
              // Normalize to 0..100 integer for display
              pct = rawPct <= 1 ? Math.round(rawPct * 100) : Math.round(rawPct);
            }

            const status = (data?.status as string) || (data?.message as string) || "running";
            const msg = pct !== null ? `${status} (${pct}%)` : status;
            set({ videoProgressText: msg });
            useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Generating short video…\n${msg}` } : m)) }));
          } catch {
            // ignore malformed progress payloads
          }
        });

        es!.addEventListener("complete", (evt) => {
          try {
            console.log("[Video] Complete event received");
            const data = JSON.parse((evt as MessageEvent).data);
            console.log("[Video] Complete data:", data);
            let url = data?.result_url || data?.resultUrl || data?.url;
            es!.close();
            es = null;
            set({ videoGenerating: false, videoProgressText: null });
            if (url) {
              // In development the backend serves media at a different origin
              // than the Vite dev server. Normalize `/media/...` paths to the
              // backend base URL so the <video> element can fetch them.
              try {
                const backendBase = (import.meta as any).env?.VITE_API_BASE;
                if (backendBase && typeof url === "string" && url.startsWith("/media/")) {
                  // Avoid double-slash when backendBase already has a trailing slash
                  url = backendBase.replace(/\/+$/u, "") + url;
                }
              } catch {
                // ignore env resolution errors and use the raw url
              }

              console.log("[Video] Final URL:", url);
              useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Generated video`, resultUrl: url } : m)) }));
              isResolved = true;
              try { if (typeof pollId === 'number') clearInterval(pollId); } catch {}
              resolve();
              return;
            }
            reject(new Error("Video generation ended without a result"));
          } catch (e) {
            console.error("[Video] Error in complete handler:", e);
            es!.close();
            es = null;
            set({ videoGenerating: false, videoProgressText: null });
            reject(e);
          }
        });

        es!.addEventListener("error", (evt) => {
          // Only handle as error if we haven't already resolved
          if (isResolved) {
            console.log("[Video] Error event after completion (expected) - ignoring");
            try {
              es!.close();
            } catch {}
            es = null;
            return;
          }

          console.error("[Video] EventSource error:", evt);

          // Try a backend status check before failing: sometimes EventSource
          // can error after the backend actually finished (race/timing). If the
          // job completed on the server, treat as success; otherwise surface the error.
          (async () => {
            try {
              const backendBase = (import.meta as any).env?.VITE_API_BASE;
              const statusUrl = backendBase
                ? `${backendBase}/api/video/status/?id=${encodeURIComponent(start.job_id)}`
                : `/api/video/status/?id=${encodeURIComponent(start.job_id)}`;
              const statusRes = await fetch(statusUrl);
              if (statusRes.ok) {
                const statusJson = await statusRes.json();
                if (statusJson.status === "complete" && statusJson.result_url) {
                  // Normalize URL as in complete handler
                  let url = statusJson.result_url;
                  if (backendBase && typeof url === "string" && url.startsWith("/media/")) {
                    url = backendBase.replace(/\/+$/u, "") + url;
                  }
                  useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Generated video`, resultUrl: url } : m)) }));
                  isResolved = true;
                  try {
                    es!.close();
                  } catch {}
                  es = null;
                  resolve();
                  return;
                }
                if (statusJson.status === "failed") {
                  const msg = statusJson.error || "Video generation failed";
                  set({ videoError: msg, videoProgressText: null });
                  useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Error: ${msg}` } : m)) }));
                  try {
                    es!.close();
                  } catch {}
                  es = null;
                  set({ videoGenerating: false });
                  reject(new Error(msg));
                  return;
                }
              }
            } catch (e) {
              console.error("[Video] status check failed:", e);
            }

            // Fallback: treat as connection error
            try {
              const data = JSON.parse((evt as MessageEvent).data || "{}");
              const msg = data?.error || "Video generation failed";
              set({ videoError: msg, videoProgressText: null });
              useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Error: ${msg}` } : m)) }));
            } catch {
              set({ videoError: "Video generation failed", videoProgressText: null });
              useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Error: Video generation failed` } : m)) }));
            }
            try { if (typeof pollId === 'number') clearInterval(pollId); } catch {}
            try {
              es!.close();
            } catch {}
            es = null;
            set({ videoGenerating: false });
            reject(new Error("Video generation error"));
          })();
        });
      });
    } catch (err) {
      console.error("[Video] generateVideo error:", err);
      try { if (typeof pollId === 'number') clearInterval(pollId); } catch {}
      const msg = err instanceof Error ? err.message : "Video generation failed";
      set((s) => ({ videoGenerating: false, videoError: s.videoError || msg, videoProgressText: null }));
      useCouncilStore.setState((s) => ({ messages: s.messages.map((m) => (m.id === videoMessageId ? { ...m, text: `Error: ${msg}` } : m)) }));
    } finally {
      try {
        if (typeof pollId === 'number') clearInterval(pollId);
      } catch {}
      try {
        es?.close();
      } catch {}
    }
  },
}));
