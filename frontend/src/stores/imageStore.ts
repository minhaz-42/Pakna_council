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
];

type ImageState = {
  enabled: boolean;
  selectedModelTag: string;
  preset: "fast" | "quality";
  generating: boolean;
  progressText: string | null;
  error: string | null;

  setEnabled: (v: boolean) => void;
  toggleEnabled: () => void;
  setSelectedModelTag: (tag: string) => void;
  setPreset: (preset: "fast" | "quality") => void;
  togglePreset: () => void;
  generateImage: (prompt: string) => Promise<void>;
};

export const useImageStore = create<ImageState>((set, get) => ({
  enabled: false,
  selectedModelTag: defaultImageModels[0]?.tag ?? "flux",
  preset: "fast",
  generating: false,
  progressText: null,
  error: null,

  setEnabled: (v) => set({ enabled: v }),
  toggleEnabled: () => set((s) => ({ enabled: !s.enabled })),
  setSelectedModelTag: (tag) => set({ selectedModelTag: tag }),
  setPreset: (preset) => set({ preset }),
  togglePreset: () => set((s) => ({ preset: s.preset === "quality" ? "fast" : "quality" })),

  generateImage: async (rawPrompt) => {
    const prompt = (rawPrompt || "").trim();
    if (!prompt) {
      set({ error: "Prompt is required", progressText: null });
      return;
    }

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
    };

    const imageMessageId = uid("img");
    const placeholder: ChatMessage = {
      id: imageMessageId,
      sessionId,
      role: "model",
      modelId: "image_gen",
      createdAtIso: nowIso(),
      text: `Generating image with ${modelTag}…`,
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
          ? `Generating image with ${modelTag}…\n(Using council-refined prompt)`
          : `Generating image with ${modelTag}…`,
      });
      set({ progressText: "Starting image generation…" });

      const req: ImageGenerateStartRequest = {
        model: modelTag,
        prompt: finalPrompt,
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
            es!.close();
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
}));
