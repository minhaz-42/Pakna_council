import { create } from "zustand";
import { persist } from "zustand/middleware";

import { defaultModels, defaultSessions } from "../mockData";
import type {
  ChatMessage,
  ChatSession,
  CouncilMode,
  CouncilModel,
  CouncilType,
  Verdict,
} from "../types";

function nowIso(): string {
  return new Date().toISOString();
}

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(16).slice(2)}-${Date.now()}`;
}

function isUuidLike(id: string): boolean {
  const s = (id || "").trim();
  // Simple UUID v4-ish matcher; good enough for routing.
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(s);
}

type HistoryItem = { role: "user" | "model"; text: string; model?: string };

function buildCouncilHistory(
  messages: ChatMessage[],
  sessionId: string,
  finalModelId: string = "council_final"
): HistoryItem[] {
  const sessionMessages = messages.filter((m) => m.sessionId === sessionId);
  const relevant = sessionMessages.filter(
    (m) => m.role === "user" || (m.role === "model" && m.modelId === finalModelId)
  );
  return relevant
    .slice(-12)
    .map((m) => ({
      role: m.role,
      text: m.text,
    }))
    .filter((h) => h.text.trim().length > 0);
}

function buildSingleModelHistory(
  messages: ChatMessage[],
  sessionId: string,
  modelId: string,
  modelTag?: string
): HistoryItem[] {
  const sessionMessages = messages.filter((m) => m.sessionId === sessionId);
  const relevant = sessionMessages.filter(
    (m) => m.role === "user" || (m.role === "model" && m.modelId === modelId)
  );
  return relevant
    .slice(-12)
    .map((m) => ({
      role: m.role,
      text: m.text,
      model: m.role === "model" ? (modelTag || undefined) : undefined,
    }))
    .filter((h) => h.text.trim().length > 0);
}

type RAGState = {
  enabled: boolean;
  directoryPath: string;
  indexedFiles: Array<{ name: string; sizeBytes: number }>;
  indexing: boolean;
  error: string | null;
};

type CouncilState = {
  mode: CouncilMode;
  councilType: CouncilType;
  generalModels: CouncilModel[];
  mathModels: CouncilModel[];
  sessions: ChatSession[];
  activeSessionId: string;
  models: CouncilModel[];
  messages: ChatMessage[];
  selectedModelId: string;
  rag: RAGState;
  webEnabled: boolean;
  // Deep reasoning UI state (Devstral)
  deepReasoning: {
    enabled: boolean;
    status: "idle" | "running" | "fallback" | "error";
    fallbackReason?: string | null;
  };
  toggleDeepReasoning: () => void;
  setDeepReasoningStatus: (status: "idle" | "running" | "fallback" | "error", reason?: string | null) => void;
  // Verification state (for math answers)
  verification: {
    verified: boolean | null;
    confidence: number;
    reason: string;
    details: string;
  };
  setVerification: (result: { verified: boolean; confidence: number; reason: string; details: string }) => void;
  clearVerification: () => void;
  // Vision state (for image-based reasoning)
  vision: {
    imagePath: string | null;
    imageDataUrl: string | null;
    imageWidth: number;
    imageHeight: number;
    imageFormat: string;
    model: string;
    fallbackReason: string | null;
  };
  setVisionImage: (dataUrl: string, width: number, height: number, format: string) => void;
  clearVisionImage: () => void;
  setVisionFallback: (reason: string) => void;
  // Toasts for transient UI messages
  toasts: Array<{ id: string; type: "info" | "success" | "warning" | "error"; message: string }>;
  addToast: (message: string, type?: "info" | "success" | "warning" | "error", timeoutMs?: number) => void;
  removeToast: (id: string) => void;
  // Ephemeral error message for UI feedback (e.g., failed math models fetch)
  errorMessage: string | null;
  setErrorMessage: (msg: string | null) => void;

  loadSessionsFromDb: () => Promise<void>;
  loadMessagesFromDb: (sessionId?: string) => Promise<void>;

  createSession: () => void;
  toggleSessionStar: (sessionId: string) => void;
  createStarredVisionSession: (opts: { title?: string; initialMessage: string }) => void;
  setActiveSessionId: (id: string) => void;
  setMode: (mode: CouncilMode) => void;
  setCouncilType: (councilType: CouncilType) => Promise<void>;
  setSelectedModelId: (modelId: string) => void;
  toggleRag: () => void;
  toggleWeb: () => void;
  setRagDirectoryPath: (path: string) => void;
  indexRagDirectory: () => Promise<void>;

  refinePromptForImage: (basePrompt: string) => Promise<string>;

  sendUserMessage: (text: string, imageDataUrl?: string) => void;
  sendCameraMotionToCouncil: (
    visionSummary: string,
    imageDataUrl?: string,
    opts?: { autoImage?: { enabled: boolean; model?: string; preset?: "fast" | "quality" | string } }
  ) => Promise<void>;
  regenerateLastPrompt: () => void;
  markVerdict: (messageId: string, verdict: Verdict) => void;
  // Simple auth & routing for landing/login/register
  view: "landing" | "login" | "register" | "chat" | "vision" | "vlm";
  setView: (v: "landing" | "login" | "register" | "chat" | "vision" | "vlm") => void;
  user: { id: string; username: string } | null;
  login: (username: string, password: string) => Promise<{ ok: boolean; error?: string }>;
  register: (username: string, password: string) => Promise<{ ok: boolean; error?: string }>;
  logout: () => void;
  // Auth tokens and helpers
  authToken: string | null;
  refreshToken: string | null;
  isAuthenticated: boolean;
  setAuthTokens: (access: string | null, refresh: string | null) => void;
  initAuth: () => Promise<void>;
};

const seedIndexedFiles: RAGState["indexedFiles"] = [];

type HydrationState = { hasHydrated: boolean; setHasHydrated: (v: boolean) => void };
export const useCouncilStore = create<CouncilState & HydrationState>()(
  persist(
    (set, get): CouncilState & HydrationState => ({
      // Hydration state
      hasHydrated: false,
      setHasHydrated: (v: boolean) => set({ hasHydrated: v }),
      mode: "council",
      councilType: "general",
      generalModels: defaultModels,
      mathModels: [],
      sessions: defaultSessions,
      activeSessionId: defaultSessions[0]?.id ?? "s-001",
      models: defaultModels,
      messages: [],
      selectedModelId: defaultModels[0]?.id ?? "qwen-awq",
      rag: {
        enabled: false,
        directoryPath: "",
        indexedFiles: seedIndexedFiles,
        indexing: false as boolean,
        error: null as string | null,
      },
      webEnabled: false,
      deepReasoning: { enabled: false, status: "idle", fallbackReason: null },
      toggleDeepReasoning: () => set((s) => ({ deepReasoning: { ...s.deepReasoning, enabled: !s.deepReasoning.enabled, status: !s.deepReasoning.enabled ? "idle" : s.deepReasoning.status, fallbackReason: null } })),
      setDeepReasoningStatus: (status, reason) => set((s) => ({ deepReasoning: { ...s.deepReasoning, status, fallbackReason: typeof reason === "string" ? reason : null } })),
      verification: { verified: null, confidence: 0, reason: "", details: "" },
      setVerification: (result) => set({ verification: result }),
      clearVerification: () => set({ verification: { verified: null, confidence: 0, reason: "", details: "" } }),
      vision: {
        imagePath: null,
        imageDataUrl: null,
        imageWidth: 0,
        imageHeight: 0,
        imageFormat: "",
        model: "llava:7b",
        fallbackReason: null,
      },
      setVisionImage: (dataUrl, width, height, format) => set({
        vision: {
          imagePath: null,
          imageDataUrl: dataUrl,
          imageWidth: width,
          imageHeight: height,
          imageFormat: format,
          model: "llava:7b",
          fallbackReason: null,
        },
      }),
      clearVisionImage: () => set({
        vision: {
          imagePath: null,
          imageDataUrl: null,
          imageWidth: 0,
          imageHeight: 0,
          imageFormat: "",
          model: "llava:7b",
          fallbackReason: null,
        },
      }),
      setVisionFallback: (reason) => set((s) => ({
        vision: { ...s.vision, fallbackReason: reason },
      })),
      // Simple auth & routing
      view: "landing",
      setView: (v) => {
        // debug: log view changes
        try { console.info('[Store] setView', v); } catch(e) {}
        set({ view: v });
      },
      authToken: null,
      refreshToken: null,
      isAuthenticated: false,

      user: null,

      // Set auth tokens locally and persist to localStorage
      setAuthTokens: (access: string | null, refresh: string | null) => {
        try { console.info('[Store] setAuthTokens'); } catch(e) {}
        set({ authToken: access, refreshToken: refresh, isAuthenticated: Boolean(access) });
        try {
          if (access) {
            localStorage.setItem('pakna-auth', JSON.stringify({ access, refresh }));
          } else {
            localStorage.removeItem('pakna-auth');
          }
        } catch (e) {
          // ignore storage failures
        }
      },

      // Initialize auth state from storage and validate via /api/auth/me
      initAuth: async () => {
        try {
          const raw = localStorage.getItem('pakna-auth');
          if (!raw) return;
          const parsed = JSON.parse(raw);
          if (parsed?.access) {
            set({ authToken: parsed.access, refreshToken: parsed.refresh, isAuthenticated: true });
            // Validate token by fetching /api/auth/me
            const res = await fetch('/api/auth/me/', { headers: { Authorization: `Bearer ${parsed.access}` } });
            if (res.ok) {
              const payload = await res.json();
              set((s) => ({
                user: { id: payload.id, username: payload.username },
                view: (s.view === "landing" || s.view === "login" || s.view === "register") ? "chat" : s.view,
              }));
            } else {
              set({ authToken: null, refreshToken: null, isAuthenticated: false, user: null });
              localStorage.removeItem('pakna-auth');
            }
          }
        } catch (e) {
          // ignore
        }
      },

      login: async (username, password) => {
        try { console.info('[Store] login', username); } catch(e) {}
        if (!username || username.trim().length < 3) {
          return { ok: false, error: "Username must be at least 3 characters" };
        }
        try {
          const res = await fetch('/api/auth/login/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) {
            return { ok: false, error: data?.error || 'Login failed' };
          }
          const user = data.user;
          set({ user: { id: user.id, username: user.username }, view: 'chat' });
          set({ authToken: data.access, refreshToken: data.refresh, isAuthenticated: true });
          try { localStorage.setItem('pakna-auth', JSON.stringify({ access: data.access, refresh: data.refresh })); } catch {}
          return { ok: true };
        } catch (e) {
          return { ok: false, error: 'Network error' };
        }
      },

      register: async (username, password) => {
        try { console.info('[Store] register', username); } catch(e) {}
        if (!username || username.trim().length < 3) {
          return { ok: false, error: "Username must be at least 3 characters" };
        }
        try {
          const res = await fetch('/api/auth/register/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) {
            return { ok: false, error: data?.error || 'Registration failed' };
          }
          const user = data.user;
          set({ user: { id: user.id, username: user.username }, view: 'chat' });
          set({ authToken: data.access, refreshToken: data.refresh, isAuthenticated: true });
          try { localStorage.setItem('pakna-auth', JSON.stringify({ access: data.access, refresh: data.refresh })); } catch {}
          return { ok: true };
        } catch (e) {
          return { ok: false, error: 'Network error' };
        }
      },

      logout: () => {
        try { console.info('[Store] logout'); } catch(e) {}
        set({ user: null, view: "landing", authToken: null, refreshToken: null, isAuthenticated: false });
        try { localStorage.removeItem('pakna-auth'); } catch {}
      },
      // Toasts
      toasts: [],
      addToast: (message: string, type: "info" | "success" | "warning" | "error" = "info", timeoutMs: number = 4000) => {
        const id = uid("t");
        set((s) => ({ toasts: [...s.toasts, { id, type, message }] }));
        // Auto-dismiss
        setTimeout(() => {
          try {
            get().removeToast(id);
          } catch {
            // ignore
          }
        }, timeoutMs);
      },
      removeToast: (id: string) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
      errorMessage: null,
      setErrorMessage: (msg: string | null) => set({ errorMessage: msg }),

      loadSessionsFromDb: async () => {
        try {
          const res = await fetch("/api/db/sessions/", { headers: get().authToken ? { Authorization: `Bearer ${get().authToken}` } : {} });
          const payload = await res.json().catch(() => null);
          if (!res.ok) return;
          const sessions = Array.isArray(payload?.sessions) ? payload.sessions : [];
          const normalized: ChatSession[] = sessions
            .map((s: any) => ({
              id: typeof s?.id === "string" ? s.id : uid("s"),
              dbId: typeof s?.id === "string" ? s.id : undefined,
              title: typeof s?.title === "string" ? s.title : "Council session",
              createdAtIso:
                typeof s?.createdAtIso === "string" && s.createdAtIso
                  ? s.createdAtIso
                  : nowIso(),
            }))
            .filter((s: ChatSession) => Boolean((s.id || "").trim()));

          if (normalized.length === 0) {
            // Create a default DB session so subsequent messages always have DB timestamps.
            const headers: Record<string, string> = { "Content-Type": "application/json" };
            if (get().authToken) headers.Authorization = `Bearer ${get().authToken}`;
            const createRes = await fetch("/api/db/sessions/", {
              method: "POST",
              headers,
              body: JSON.stringify({ title: "Council session" }),
            });
            const createPayload = await createRes.json().catch(() => null);
            const session = createPayload?.session;
            if (createRes.ok && session?.id) {
              const s: ChatSession = {
                id: String(session.id),
                dbId: String(session.id),
                title: typeof session?.title === "string" ? session.title : "Council session",
                createdAtIso: typeof session?.createdAtIso === "string" ? session.createdAtIso : nowIso(),
              };
              set({ sessions: [s], activeSessionId: s.id });
              await get().loadMessagesFromDb(s.id);
            }
            return;
          }

                const starredById = new Map(
                  (get().sessions || []).filter((s) => Boolean(s.starred)).map((s) => [s.id, true] as const)
                );
                const merged = normalized.map((s) => ({ ...s, starred: starredById.get(s.id) ? true : undefined }));

                const nextActive = merged.find((s: ChatSession) => s.id === get().activeSessionId)?.id
                  ?? merged[0]?.id
                  ?? get().activeSessionId;

                set({ sessions: merged, activeSessionId: nextActive });
        } catch {
          // ignore (fallback to local persisted sessions)
        }
      },

      loadMessagesFromDb: async (sessionId) => {
        const sid = (sessionId || get().activeSessionId || "").trim();
        if (!isUuidLike(sid)) return;
        const ct = get().councilType;
        const knownModels = get().models;
        const modelIdFromTag = (tag: string): { id?: string; name?: string } => {
          const t = (tag || "").trim();
          if (!t) return {};
          const found = knownModels.find((m) => (m.ollamaModel ?? "").trim() === t);
          return found ? { id: found.id, name: found.name } : {};
        };
        try {
          const res = await fetch(`/api/db/sessions/${encodeURIComponent(sid)}/messages/?councilType=${encodeURIComponent(ct)}`, { headers: get().authToken ? { Authorization: `Bearer ${get().authToken}` } : {} });
          const payload = await res.json().catch(() => null);
          if (!res.ok) return;
          const msgs = Array.isArray(payload?.messages) ? payload.messages : [];
          const normalized: ChatMessage[] = msgs
            .map((m: any) => {
              const dbId = typeof m?.id === "string" ? m.id : "";
              const createdAtIso = typeof m?.createdAtIso === "string" ? m.createdAtIso : nowIso();
              const councilType = typeof m?.councilType === "string" ? m.councilType : ct;
              const metrics = m?.metrics && typeof m.metrics === "object" ? m.metrics : {};

              const rawModelId = typeof m?.modelId === "string" && m.modelId ? m.modelId : "";
              const rawModelTag = typeof m?.modelTag === "string" && m.modelTag ? m.modelTag : "";
              const tagOrId = (rawModelTag || rawModelId).trim();
              const mapped = modelIdFromTag(tagOrId);

              const bestModelTag = typeof metrics?.bestModel === "string" ? String(metrics.bestModel) : "";
              const bestMapped = modelIdFromTag(bestModelTag);
              const synthModelTag = typeof metrics?.synthModel === "string" ? String(metrics.synthModel) : "";

              return {
                id: dbId ? `db-${dbId}` : uid("m"),
                dbId: dbId || undefined,
                sessionId: sid,
                councilType,
                role: m?.role === "user" ? "user" : "model",
                // Backend may store modelId as the Ollama tag; map to our internal model ids when possible.
                modelId: mapped.id ?? (rawModelId ? rawModelId : undefined),
                ...(bestModelTag
                  ? {
                      bestModelTag,
                      bestModelId: bestMapped.id,
                      bestModelName: bestMapped.name ?? bestModelTag,
                    }
                  : {}),
                ...(synthModelTag ? { synthModelTag } : {}),
                createdAtIso,
                text: typeof m?.text === "string" ? m.text : "",
                verdict: typeof m?.verdict === "string" ? (m.verdict as any) : undefined,
              } as ChatMessage;
            })
            .filter((m: ChatMessage) => Boolean((m.createdAtIso || "").trim()));

          set((state) => ({
            messages: [
              ...state.messages.filter(
                (m) => !(m.sessionId === sid && (m.councilType ?? "general") === ct)
              ),
              ...normalized,
            ],
          }));
        } catch {
          // ignore
        }
      },

      createSession: () => {
        void (async () => {
          try {
            const headers: Record<string,string> = { "Content-Type": "application/json" };
            if (get().authToken) headers.Authorization = `Bearer ${get().authToken}`;
            const res = await fetch("/api/db/sessions/", {
              method: "POST",
              headers,
              body: JSON.stringify({ title: "New session" }),
            });
            const payload = await res.json().catch(() => null);
            const s = payload?.session;
            if (res.ok && s?.id) {
              const session: ChatSession = {
                id: String(s.id),
                dbId: String(s.id),
                title: typeof s?.title === "string" ? s.title : "New session",
                createdAtIso: typeof s?.createdAtIso === "string" ? s.createdAtIso : nowIso(),
              };
              set((state) => ({ sessions: [session, ...state.sessions], activeSessionId: session.id }));
              await get().loadMessagesFromDb(session.id);
              return;
            }
          } catch {
            // ignore
          }

          // Fallback (local-only)
          const session: ChatSession = {
            id: uid("s"),
            title: "New session",
            createdAtIso: nowIso(),
          };
          set((state) => ({ sessions: [session, ...state.sessions], activeSessionId: session.id }));
        })();
      },

      toggleSessionStar: (sessionId) => {
        const sid = (sessionId || "").trim();
        if (!sid) return;
        set((state) => ({
          sessions: state.sessions.map((s) =>
            s.id === sid ? { ...s, starred: !Boolean(s.starred) } : s
          ),
        }));
      },

      createStarredVisionSession: (opts) => {
        const initialMessage = (opts?.initialMessage || "").trim();
        if (!initialMessage) return;
        const title = (opts?.title || "Vision Pipeline").trim() || "Vision Pipeline";

        void (async () => {
          // Try DB-backed session first.
          try {
            const headers: Record<string,string> = { "Content-Type": "application/json" };
            if (get().authToken) headers.Authorization = `Bearer ${get().authToken}`;
            const res = await fetch("/api/db/sessions/", {
              method: "POST",
              headers,
              body: JSON.stringify({ title }),
            });
            const payload = await res.json().catch(() => null);
            const s = payload?.session;
            if (res.ok && s?.id) {
              const session: ChatSession = {
                id: String(s.id),
                dbId: String(s.id),
                title: typeof s?.title === "string" ? s.title : title,
                createdAtIso: typeof s?.createdAtIso === "string" ? s.createdAtIso : nowIso(),
                starred: true,
              };
              set((state) => ({ sessions: [session, ...state.sessions], activeSessionId: session.id }));
              get().setView("chat");
              await get().loadMessagesFromDb(session.id);
              // This will start the chat based on the vision result.
              get().sendUserMessage(initialMessage);
              return;
            }
          } catch {
            // ignore
          }

          // Fallback (local-only)
          const session: ChatSession = {
            id: uid("s"),
            title,
            createdAtIso: nowIso(),
            starred: true,
          };
          set((state) => ({ sessions: [session, ...state.sessions], activeSessionId: session.id }));
          get().setView("chat");
          get().sendUserMessage(initialMessage);
        })();
      },

      setActiveSessionId: (id) => {
        set({ activeSessionId: id });
        void get().loadMessagesFromDb(id);
      },
      setMode: (mode) => set({ mode }),

      setCouncilType: async (councilType) => {
        const current = get().councilType;
        if (councilType === current) return;

        if (councilType === "general") {
          const generalModels = get().generalModels;
          set({ councilType, models: generalModels });
          return;
        }

        // math
        const existing = get().mathModels;
        if (existing.length) {
          set({ councilType, models: existing });
          return;
        }

        try {
          const res = await fetch("/api/math-council/models/", { headers: get().authToken ? { Authorization: `Bearer ${get().authToken}` } : {} });
          const payload = await res.json().catch(() => null);
          if (!res.ok || !payload?.models || !Array.isArray(payload.models)) {
            const details = payload?.details || payload?.error || `HTTP ${res.status}`;
            throw new Error(details);
          }

          const palette = defaultModels.map((m) => m.colorClass).filter(Boolean);
          const nextModels: CouncilModel[] = payload.models
            .map((m: any, idx: number) => {
              const id = typeof m?.id === "string" ? m.id : `math_${idx + 1}`;
              const name = typeof m?.name === "string" ? m.name : (typeof m?.tag === "string" ? m.tag : id);
              const tag = typeof m?.tag === "string" ? m.tag : "";
              const colorClass = palette[idx % palette.length] || "text-council-muted";
              return {
                id,
                name,
                ollamaModel: tag,
                colorClass,
                status: "idle",
                metrics: { tokens: 0 },
              } as CouncilModel;
            })
            .filter((m: CouncilModel) => Boolean((m.ollamaModel ?? "").trim()));

          set({ councilType, mathModels: nextModels, models: nextModels, errorMessage: null });
          return;
        } catch (err) {
          const details = (err instanceof Error && err.message) ? err.message : String(err);
          console.error("Failed to load math models:", details);
          // Revert to general models and surface an error to the UI
          set({ councilType: "general", models: get().generalModels, errorMessage: `Failed to load math models: ${details}` });
          // Keep the error visible until the user retries or dismisses it via the UI.
          return;
        }


      },

      setSelectedModelId: (modelId) => set({ selectedModelId: modelId }),

      toggleRag: () =>
        set((state) => ({ rag: { ...state.rag, enabled: !state.rag.enabled } })),

      toggleWeb: () => set((state) => ({ webEnabled: !state.webEnabled })),

      refinePromptForImage: async (basePrompt) => {
        const prompt = (basePrompt || "").trim();
        if (!prompt) throw new Error("Prompt is required");

        const { activeSessionId, councilType } = get();
        const finalModelId = councilType === "math" ? "math_council_final" : "council_final";
        const streamBase = councilType === "math" ? "/api/math-council" : "/api/council";
        const targetModels = get().models;

        const tags = targetModels
          .map((m) => (m.ollamaModel ?? "").trim())
          .filter(Boolean);
        if (tags.length === 0) throw new Error("No council models configured");

        const promptEngineerInstruction =
          "You are an expert Stable Diffusion prompt engineer. " +
          "Rewrite the user request into a vivid, highly visual image prompt suitable for Stable Diffusion. " +
          "Include style, lighting, composition, lens/camera hints, and key details. " +
          "Return ONLY the final prompt text (no markdown, no explanations).\n\n" +
          `USER_REQUEST:\n${prompt}`;

        // Create per-model placeholders (so UI shows each refined prompt).
        const responseIdByModelId = new Map<string, string>();
        const startedAtMsByModelId = new Map<string, number>();
        const placeholderMessages: ChatMessage[] = [];

        for (const model of targetModels) {
          const responseId = uid("r");
          responseIdByModelId.set(model.id, responseId);
          const startedAtMs = performance.now();
          startedAtMsByModelId.set(model.id, startedAtMs);
          placeholderMessages.push({
            id: responseId,
            sessionId: activeSessionId,
            role: "model",
            modelId: model.id,
            createdAtIso: nowIso(),
            text: "",
            verdict: "unmarked",
          });
        }

        const finalResponseId = uid("final");
        const finalMessage: ChatMessage = {
          id: finalResponseId,
          sessionId: activeSessionId,
          role: "model",
          modelId: finalModelId,
          createdAtIso: nowIso(),
          text: "Refining prompt…",
          verdict: "unmarked",
        };

        // Mark models as processing + append placeholders.
        set((state) => ({
          models: state.models.map((m) => {
            const startedAtMs = startedAtMsByModelId.get(m.id);
            if (startedAtMs === undefined) return m;
            return {
              ...m,
              status: "processing",
              metrics: {
                tokens: 0,
                startedAtMs,
              },
            };
          }),
          messages: [...state.messages, ...placeholderMessages, finalMessage],
        }));

        // Buffered streaming appends to avoid re-rendering on every token.
        const pendingByMessageId = new Map<string, string>();
        let rafId: number | null = null;

        const flushPending = () => {
          rafId = null;
          if (pendingByMessageId.size === 0) return;
          const chunksById = new Map(pendingByMessageId);
          pendingByMessageId.clear();
          useCouncilStore.setState((s) => ({
            messages: s.messages.map((m) => {
              const add = chunksById.get(m.id);
              if (!add) return m;
              return { ...m, text: (m.text || "") + add };
            }),
          }));
        };

        const bufferAppend = (messageId: string, chunk: string) => {
          if (!chunk) return;
          pendingByMessageId.set(messageId, (pendingByMessageId.get(messageId) || "") + chunk);
          if (rafId === null) rafId = requestAnimationFrame(flushPending);
        };

        // 5 minute inactivity timeout.
        const INACTIVITY_TIMEOUT_MS = 5 * 60_000;

        const startRes = await fetch(`${streamBase}/stream/start/`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt: promptEngineerInstruction,
            models: tags,
            history: [],
            fastFinal: true,
          }),
        });

        const startPayload = await startRes.json().catch(() => null);
        if (!startRes.ok || !startPayload?.id) {
          const details = startPayload?.details || startPayload?.error || `HTTP ${startRes.status}`;
          throw new Error(details);
        }

        const streamId: string = startPayload.id;

        return await new Promise<string>((resolve, reject) => {
          const es = new EventSource(`${streamBase}/stream/?id=${encodeURIComponent(streamId)}`);

          const modelIdByTag = new Map<string, string>();
          for (const m of targetModels) {
            const tag = (m.ollamaModel ?? "").trim();
            if (tag) modelIdByTag.set(tag, m.id);
          }

          let finalText = "";
          let answerEnds = 0;
          let finalEnded = false;
          let timer: number | null = null;

          const cleanup = () => {
            if (timer !== null) window.clearTimeout(timer);
            timer = null;
          };

          const resetTimer = () => {
            if (timer !== null) window.clearTimeout(timer);
            timer = window.setTimeout(() => {
              try {
                es.close();
              } catch {
                // ignore
              }
              reject(new Error("Timed out (5 min) waiting for council prompt refinement"));
            }, INACTIVITY_TIMEOUT_MS);
          };

          const maybeFinish = () => {
            if (answerEnds >= tags.length && finalEnded) {
              cleanup();
              es.close();
              const out = (finalText || "").trim();
              if (!out) {
                reject(new Error("Council returned an empty refined prompt"));
                return;
              }
              resolve(out);
            }
          };

          resetTimer();

          es.addEventListener("start", (evt) => {
            resetTimer();
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              if (data?.model === finalModelId && data?.stage === "final") {
                useCouncilStore.setState((s) => ({
                  messages: s.messages.map((m) => (m.id === finalResponseId ? { ...m, text: "" } : m)),
                }));
              }
            } catch {
              // ignore
            }
          });

          es.addEventListener("token", (evt) => {
            resetTimer();
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              const stage = data?.stage;
              const token: string = data?.token || "";
              if (!token) return;

              if (data?.model === finalModelId && stage === "final") {
                finalText += token;
                bufferAppend(finalResponseId, token);
                return;
              }

              const tag: string = data?.model || "";
              const modelId = modelIdByTag.get(tag);
              if (!modelId) return;
              const responseId = responseIdByModelId.get(modelId);
              if (!responseId) return;
              bufferAppend(responseId, token);

              useCouncilStore.setState((s) => ({
                models: s.models.map((m) =>
                  m.id === modelId
                    ? {
                        ...m,
                        metrics: {
                          ...m.metrics,
                          tokens: (m.metrics.tokens ?? 0) + 1,
                          firstTokenAtMs: m.metrics.firstTokenAtMs ?? performance.now(),
                        },
                      }
                    : m
                ),
              }));
            } catch {
              // ignore
            }
          });

          es.addEventListener("synth_error", (evt) => {
            resetTimer();
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              const msg: string = data?.message || "Deep reasoning synthesis failed";
              if (data?.model === finalModelId && data?.stage === "final") {
                useCouncilStore.setState((s) => ({
                  messages: s.messages.map((m) =>
                    m.id === finalResponseId && !m.text.trim().length ? { ...m, text: String(msg) } : m
                  ),
                }));
                get().setDeepReasoningStatus("error", msg);
              }
            } catch {
              // ignore
            }
          });

          es.addEventListener("end", (evt) => {
            resetTimer();
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              const stage = data?.stage;
              const ok: boolean = Boolean(data?.ok);

              if (data?.model === finalModelId && stage === "final") {
                finalEnded = true;
                if (!ok) {
                  const errMsg = data?.error || "Council refinement failed";
                  useCouncilStore.setState((s) => ({
                    messages: s.messages.map((m) =>
                      m.id === finalResponseId && !m.text.trim().length
                        ? { ...m, text: String(errMsg) }
                        : m
                    ),
                  }));
                }
                maybeFinish();
                return;
              }

              if (stage === "answer") {
                answerEnds += 1;

                const tag: string = data?.model || "";
                const modelId = modelIdByTag.get(tag);
                if (modelId) {
                  const responseId = responseIdByModelId.get(modelId);
                  if (responseId && !ok) {
                    useCouncilStore.setState((s) => ({
                      messages: s.messages.map((m) =>
                        m.id === responseId && !m.text.trim().length
                          ? {
                              ...m,
                              text: (data?.error || "Model failed") as string,
                            }
                          : m
                      ),
                    }));
                  }

                  useCouncilStore.setState((s) => ({
                    models: s.models.map((m) =>
                      m.id === modelId
                        ? {
                            ...m,
                            status: ok ? "completed" : "error",
                            metrics: {
                              ...m.metrics,
                              completedAtMs: performance.now(),
                            },
                          }
                        : m
                    ),
                  }));
                }

                maybeFinish();
              }
            } catch (e) {
              cleanup();
              try {
                es.close();
              } catch {
                // ignore
              }
              reject(e);
            }
          });

          es.addEventListener("verification", (evt) => {
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              useCouncilStore.setState((s) => ({
                verification: {
                  verified: data?.verified ?? false,
                  confidence: data?.confidence ?? 0,
                  reason: data?.reason ?? "",
                  details: data?.details ?? "",
                },
              }));

              // Show a toast with verification result
              const confPct = Math.round((data?.confidence ?? 0) * 100);
              if (data?.verified) {
                useCouncilStore.getState().addToast(`Verified answer (${confPct}%)`, "success", 6000);
              } else {
                useCouncilStore.getState().addToast(`Answer unverified (${confPct}%) - ${data?.reason ?? ""}`, "warning", 9000);
              }
            } catch (e) {
              console.warn("Failed to parse verification event", e);
            }
          });

          es.addEventListener("vision_metadata", (evt) => {
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              useCouncilStore.setState((s) => ({
                vision: {
                  ...s.vision,
                  model: data?.model ?? "llava:7b",
                  imageWidth: data?.image_width ?? 0,
                  imageHeight: data?.image_height ?? 0,
                },
              }));
            } catch (e) {
              console.warn("Failed to parse vision_metadata event", e);
            }
          });

          es.addEventListener("warning", (evt) => {
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              const reason = data?.reason || data?.message || "Unknown warning";
              
              // Check if it's a vision fallback warning
              if (reason.includes("vision") || reason === "image_encode_failed" || reason === "stream_failed") {
                const msg = data?.message ?? "Vision processing failed";
                useCouncilStore.setState((s) => ({
                  vision: {
                    ...s.vision,
                    fallbackReason: msg,
                  },
                }));
                useCouncilStore.getState().addToast(`Vision fallback: ${msg}`, "warning", 8000);
              } else {
                // Generic warning toast
                useCouncilStore.getState().addToast(`Warning: ${data?.message ?? reason}`, "warning", 6000);
              }
            } catch (e) {
              console.warn("Failed to parse warning event", e);
            }
          });

          es.onerror = () => {
            cleanup();
            try {
              es.close();
            } catch {
              // ignore
            }
            reject(new Error("Council stream connection failed"));
          };
        });
      },

      setRagDirectoryPath: (path) =>
        set((state) => ({ rag: { ...state.rag, directoryPath: path } })),

      indexRagDirectory: async () => {
        const directoryPath = get().rag.directoryPath.trim();
        if (!directoryPath) return;

        set((state) => ({
          rag: {
            ...state.rag,
            indexing: true,
            error: null,
          },
        }));

        try {
          const headers: Record<string, string> = { "Content-Type": "application/json" };
          if (get().authToken) headers.Authorization = `Bearer ${get().authToken}`;
          const res = await fetch("/api/rag/index/", {
            method: "POST",
            headers,
            body: JSON.stringify({ directoryPath }),
          });

          const payload = await res.json().catch(() => null);
          if (!res.ok) {
            const msg =
              (payload && typeof payload.error === "string" && payload.error) ||
              `Index failed (${res.status})`;
            throw new Error(msg);
          }

          const files = Array.isArray(payload?.files) ? payload.files : [];
          const normalizedPath =
            payload && typeof payload.directoryPath === "string" ? payload.directoryPath : directoryPath;

          set((state) => ({
            rag: {
              ...state.rag,
              directoryPath: normalizedPath,
              indexedFiles: files,
              indexing: false,
              error: null,
            },
          }));
        } catch (err) {
          const message = err instanceof Error ? err.message : "Index failed";
          set((state) => ({
            rag: {
              ...state.rag,
              indexing: false,
              error: message,
            },
          }));
        }
      },

      sendCameraMotionToCouncil: async (visionSummary, imageDataUrl, opts) => {
        const summary = (visionSummary || "").trim();
        const hasImage = Boolean(imageDataUrl && imageDataUrl.trim().length);
        if (!summary && !hasImage) return;

        const autoImage = opts?.autoImage;
        const autoImageEnabled = Boolean(autoImage?.enabled);

        const { activeSessionId, councilType } = get();
        const finalModelId = councilType === "math" ? "math_council_final" : "council_final";
        const streamBase = councilType === "math" ? "/api/math-council" : "/api/council";
        const priorMessages = get().messages;
        const targetModels = get().models;
        const tags = targetModels
          .map((m) => (m.ollamaModel ?? "").trim())
          .filter(Boolean);
        if (tags.length === 0) return;

        const prompt =
          "Camera motion event.\n\n" +
          (summary ? `Vision model summary:\n${summary}\n\n` : "") +
          "Council task: Based on the image and summary, decide what movement/event is happening. " +
          "Answer in 1-3 sentences.";

        const userMessage: ChatMessage = {
          id: uid("m"),
          sessionId: activeSessionId,
          councilType,
          role: "user",
          createdAtIso: nowIso(),
          text: prompt,
          imageDataUrl: hasImage ? (imageDataUrl as string) : undefined,
        };

        const responseIdByModelId = new Map<string, string>();
        const startedAtMsByModelId = new Map<string, number>();
        const placeholderMessages: ChatMessage[] = [];

        for (const model of targetModels) {
          const tag = (model.ollamaModel ?? "").trim();
          if (!tag) continue;
          const responseId = uid("r");
          responseIdByModelId.set(model.id, responseId);
          const startedAtMs = performance.now();
          startedAtMsByModelId.set(model.id, startedAtMs);
          placeholderMessages.push({
            id: responseId,
            sessionId: activeSessionId,
            councilType,
            role: "model",
            modelId: model.id,
            createdAtIso: nowIso(),
            text: "",
            verdict: "unmarked",
          });
        }

        const finalResponseId = uid("final");
        const finalMessage: ChatMessage = {
          id: finalResponseId,
          sessionId: activeSessionId,
          councilType,
          role: "model",
          modelId: finalModelId,
          createdAtIso: nowIso(),
          text: "Processing final answer…",
          verdict: "unmarked",
        };

        set((state) => ({
          models: state.models.map((m) => {
            const startedAtMs = startedAtMsByModelId.get(m.id);
            if (startedAtMs === undefined) return m;
            return {
              ...m,
              status: "processing",
              metrics: {
                tokens: 0,
                startedAtMs,
              },
            };
          }),
          messages: [...state.messages, userMessage, ...placeholderMessages, finalMessage],
        }));

        // Buffered streaming appends to avoid re-rendering on every token.
        const pendingByMessageId = new Map<string, string>();
        let rafId: number | null = null;

        const flushPending = () => {
          rafId = null;
          if (pendingByMessageId.size === 0) return;
          const chunksById = new Map(pendingByMessageId);
          pendingByMessageId.clear();
          useCouncilStore.setState((s) => ({
            messages: s.messages.map((m) => {
              const add = chunksById.get(m.id);
              if (!add) return m;
              return { ...m, text: (m.text || "") + add };
            }),
          }));
        };

        const bufferAppend = (messageId: string, chunk: string) => {
          if (!chunk) return;
          pendingByMessageId.set(messageId, (pendingByMessageId.get(messageId) || "") + chunk);
          if (rafId === null) rafId = requestAnimationFrame(flushPending);
        };

        const history = buildCouncilHistory(priorMessages, activeSessionId, finalModelId);

        try {
          const startRes = await fetch(`${streamBase}/stream/start/`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              sessionId: activeSessionId,
              prompt,
              models: tags,
              history,
              image: hasImage ? imageDataUrl : undefined,
              visionSummary: summary || undefined,
              autoImage: councilType === "general" && autoImageEnabled
                ? {
                    enabled: true,
                    model: (autoImage?.model || "").trim() || undefined,
                    preset: (autoImage as any)?.preset,
                  }
                : undefined,
            }),
          });

          const startPayload = await startRes.json().catch(() => null);
          if (!startRes.ok || !startPayload?.id) {
            const details = startPayload?.details || startPayload?.error || `HTTP ${startRes.status}`;
            throw new Error(details);
          }

          // Best-effort: stamp DB timestamp/id onto the user message for correct history ordering.
          try {
            const userDbId: string = typeof startPayload?.userMessage?.id === "string" ? startPayload.userMessage.id : "";
            const userCreatedAtIso: string =
              typeof startPayload?.userMessage?.createdAtIso === "string" ? startPayload.userMessage.createdAtIso : "";
            if (userDbId || userCreatedAtIso) {
              useCouncilStore.setState((s) => ({
                messages: s.messages.map((m) =>
                  m.id === userMessage.id
                    ? {
                        ...m,
                        ...(userDbId ? { dbId: userDbId } : {}),
                        ...(userCreatedAtIso ? { createdAtIso: userCreatedAtIso } : {}),
                      }
                    : m
                ),
              }));
            }
          } catch {
            // ignore
          }

          await new Promise<void>((resolve, reject) => {
            const es = new EventSource(`${streamBase}/stream/?id=${encodeURIComponent(startPayload.id)}`);

            let imgEs: EventSource | null = null;
            let imageMessageId: string | null = null;

            const ensureImagePlaceholder = (modelTag?: string, promptText?: string) => {
              if (imageMessageId) return imageMessageId;
              const id = uid("img");
              imageMessageId = id;
              const tagLabel = modelTag ? ` (${modelTag})` : "";
              const txt =
                "Generating image from council final" +
                tagLabel +
                (promptText ? `\n\nPrompt:\n${promptText}` : "") +
                "\n\nStarting…";
              const msg: ChatMessage = {
                id,
                sessionId: activeSessionId,
                councilType,
                role: "model",
                modelId: "image_gen",
                createdAtIso: nowIso(),
                text: txt,
                contentType: "image",
                verdict: "unmarked",
              };
              useCouncilStore.setState((s) => ({ messages: [...s.messages, msg] }));
              return id;
            };

            const updateImageMessage = (patch: Partial<ChatMessage>) => {
              if (!imageMessageId) return;
              useCouncilStore.setState((s) => ({
                messages: s.messages.map((m) => (m.id === imageMessageId ? { ...m, ...patch } : m)),
              }));
            };

            const startImageStream = (imageStreamId: string, modelTag?: string, promptText?: string) => {
              if (!imageStreamId) return;
              if (imgEs) return;

              ensureImagePlaceholder(modelTag, promptText);
              imgEs = new EventSource(`/api/image/generate/stream/?id=${encodeURIComponent(imageStreamId)}`);

              imgEs.addEventListener("start", () => {
                updateImageMessage({ text: (promptText ? `Prompt:\n${promptText}\n\n` : "") + "Generating…" });
              });

              imgEs.addEventListener("progress", (evt) => {
                try {
                  const data = JSON.parse((evt as MessageEvent).data);
                  const pct = typeof data?.pct === "number" ? Math.round(data.pct * 100) : null;
                  const status = data?.status || "progress";
                  const line = pct !== null ? `${status} (${pct}%)` : status;
                  updateImageMessage({ text: (promptText ? `Prompt:\n${promptText}\n\n` : "") + line });
                } catch {
                  // ignore
                }
              });

              imgEs.addEventListener("image", (evt) => {
                try {
                  const data = JSON.parse((evt as MessageEvent).data);
                  const url = data?.dataUrl;
                  if (!url) return;
                  updateImageMessage({ imageDataUrl: url, text: modelTag ? `Generated (${modelTag})` : "Generated" });
                } catch {
                  // ignore
                }
              });

              imgEs.addEventListener("image_error", (evt) => {
                try {
                  const data = JSON.parse((evt as MessageEvent).data);
                  const msg = data?.error || "Image generation failed";
                  const hint = typeof data?.hint === "string" ? data.hint : "";
                  const details = typeof data?.details === "string" ? data.details : "";
                  const autostartError = typeof data?.autostartError === "string" ? data.autostartError : "";
                  const autostart = data?.autostart;
                  const autostartReason = typeof autostart?.reason === "string" ? autostart.reason : "";
                  const autostartHint = typeof autostart?.hint === "string" ? autostart.hint : "";

                  const extra = [
                    hint,
                    details,
                    autostartError ? `Autostart error: ${autostartError}` : "",
                    autostartReason ? `Autostart reason: ${autostartReason}` : "",
                    autostartHint ? `Autostart hint: ${autostartHint}` : "",
                  ]
                    .filter((x) => typeof x === "string" && x.trim().length)
                    .join("\n");

                  updateImageMessage({ text: extra ? `Error: ${msg}\n${extra}` : `Error: ${msg}` });
                } catch {
                  updateImageMessage({ text: "Error: Image generation failed" });
                }
              });

              imgEs.addEventListener("end", () => {
                try {
                  imgEs?.close();
                } catch {
                  // ignore
                }
                imgEs = null;
              });

              imgEs.onerror = () => {
                try {
                  imgEs?.close();
                } catch {
                  // ignore
                }
                imgEs = null;
                updateImageMessage({ text: "Error: Image stream connection failed" });
              };
            };

            const modelIdByTag = new Map<string, string>();
            for (const m of targetModels) {
              const tag = (m.ollamaModel ?? "").trim();
              if (tag) modelIdByTag.set(tag, m.id);
            }

            let answerEnds = 0;
            let finalEnded = false;

            const maybeFinish = () => {
              if (answerEnds >= tags.length && finalEnded) {
                es.close();
                resolve();
              }
            };

            es.addEventListener("start", (evt) => {
              try {
                const data = JSON.parse((evt as MessageEvent).data);
                if (data?.model === finalModelId && data?.stage === "final") {
                  useCouncilStore.setState((s) => ({
                    messages: s.messages.map((m) => (m.id === finalResponseId ? { ...m, text: "" } : m)),
                  }));
                }
              } catch {
                // ignore
              }
            });

            es.addEventListener("token", (evt) => {
              try {
                const data = JSON.parse((evt as MessageEvent).data);
                const stage = data?.stage;
                const token: string = data?.token || "";
                if (!token) return;

                if (data?.model === finalModelId && stage === "final") {
                  bufferAppend(finalResponseId, token);
                  return;
                }

                const tag: string = data?.model || "";
                const modelId = modelIdByTag.get(tag);
                if (!modelId) return;
                const responseId = responseIdByModelId.get(modelId);
                if (!responseId) return;

                bufferAppend(responseId, token);

                useCouncilStore.setState((s) => ({
                  models: s.models.map((m) =>
                    m.id === modelId
                      ? {
                          ...m,
                          metrics: {
                            ...m.metrics,
                            tokens: (m.metrics.tokens ?? 0) + 1,
                            firstTokenAtMs: m.metrics.firstTokenAtMs ?? performance.now(),
                          },
                        }
                      : m
                  ),
                }));
              } catch {
                // ignore
              }
            });

            es.addEventListener("end", (evt) => {
              try {
                const data = JSON.parse((evt as MessageEvent).data);
                const stage = data?.stage;
                const ok: boolean = Boolean(data?.ok);

                const dbMessageId: string = typeof data?.dbMessageId === "string" ? data.dbMessageId : "";
                const dbCreatedAtIso: string = typeof data?.createdAtIso === "string" ? data.createdAtIso : "";

                if (data?.model === finalModelId && stage === "final") {
                  finalEnded = true;

                  if (dbMessageId || dbCreatedAtIso) {
                    useCouncilStore.setState((s) => ({
                      messages: s.messages.map((m) =>
                        m.id === finalResponseId
                          ? {
                              ...m,
                              ...(dbMessageId ? { dbId: dbMessageId } : {}),
                              ...(dbCreatedAtIso ? { createdAtIso: dbCreatedAtIso } : {}),
                            }
                          : m
                      ),
                    }));
                  }

                  if (councilType === "general") {
                    const imageStreamId: string = typeof data?.imageStreamId === "string" ? data.imageStreamId : "";
                    const imageModel: string = typeof data?.imageModel === "string" ? data.imageModel : "";
                    const imagePrompt: string = typeof data?.imagePrompt === "string" ? data.imagePrompt : "";
                    if (ok && imageStreamId) {
                      // Do not block the council stream completion on image generation.
                      startImageStream(imageStreamId, imageModel || undefined, imagePrompt || undefined);
                    }
                  }

                  if (!ok) {
                    useCouncilStore.setState((s) => ({
                      messages: s.messages.map((m) =>
                        m.id === finalResponseId && !m.text.trim().length
                          ? {
                              ...m,
                              text:
                                "Error producing final answer.\n" +
                                "- Ensure Ollama is running: brew services start ollama\n" +
                                "\n" +
                                (data?.error || "Council stream failed"),
                            }
                          : m
                      ),
                    }));
                  }
                  maybeFinish();
                  return;
                }

                if (stage === "answer") {
                  answerEnds += 1;

                  const tag: string = data?.model || "";
                  const modelId = modelIdByTag.get(tag);
                  if (modelId) {
                    const responseId = responseIdByModelId.get(modelId);

                    if (responseId && (dbMessageId || dbCreatedAtIso)) {
                      useCouncilStore.setState((s) => ({
                        messages: s.messages.map((m) =>
                          m.id === responseId
                            ? {
                                ...m,
                                ...(dbMessageId ? { dbId: dbMessageId } : {}),
                                ...(dbCreatedAtIso ? { createdAtIso: dbCreatedAtIso } : {}),
                              }
                            : m
                        ),
                      }));
                    }

                    if (responseId && !ok) {
                      useCouncilStore.setState((s) => ({
                        messages: s.messages.map((m) =>
                          m.id === responseId && !m.text.trim().length
                            ? {
                                ...m,
                                text:
                                  "Error talking to local model.\n" +
                                  "- Ensure Ollama is running: brew services start ollama\n\n" +
                                  (data?.error || "Model failed"),
                              }
                            : m
                        ),
                      }));
                    }

                    useCouncilStore.setState((s) => ({
                      models: s.models.map((m) =>
                        m.id === modelId
                          ? {
                              ...m,
                              status: ok ? "completed" : "error",
                              metrics: {
                                ...m.metrics,
                                completedAtMs: performance.now(),
                              },
                            }
                          : m
                      ),
                    }));
                  }

                  maybeFinish();
                  return;
                }
              } catch {
                // ignore
              }
            });

            es.onerror = () => {
              es.close();
              try {
                imgEs?.close();
              } catch {
                // ignore
              }
              useCouncilStore.setState((s) => ({
                messages: s.messages.map((m) =>
                  m.id === finalResponseId
                    ? {
                        ...m,
                        text:
                          "Streaming connection failed.\n" +
                          "- Refresh the page and try again\n" +
                          "- Ensure the backend is running on :8000\n",
                      }
                    : m
                ),
              }));
              reject(new Error("Streaming connection failed"));
            };
          });
        } catch (err) {
          const message = err instanceof Error ? err.message : String(err);
          useCouncilStore.setState((s) => ({
            messages: s.messages.map((m) =>
              m.id === finalResponseId
                ? {
                    ...m,
                    text:
                      "Error producing final answer.\n" +
                      "- Ensure Ollama is running: brew services start ollama\n\n" +
                      message,
                  }
                : m
            ),
          }));
          throw err;
        }
      },

      sendUserMessage: (text, imageDataUrl) => {
    let trimmed = text.trim();
    const hasImage = Boolean(imageDataUrl && imageDataUrl.trim().length);
    if (!trimmed && hasImage) {
      trimmed = "Describe this image.";
    }
    if (!trimmed && !hasImage) return;

    const { activeSessionId, mode, selectedModelId, webEnabled, councilType } = get();

    const priorMessages = get().messages;

    const targetModels = get().models;

    const finalModelId = councilType === "math" ? "math_council_final" : "council_final";
    const streamBase = councilType === "math" ? "/api/math-council" : "/api/council";

    const userMessage: ChatMessage = {
      id: uid("m"),
      sessionId: activeSessionId,
      councilType,
      role: "user",
      createdAtIso: nowIso(),
      text: trimmed,
    };

    // Create placeholders + mark processing (single atomic update).
    const responseIdByModelId = new Map<string, string>();
    const startedAtMsByModelId = new Map<string, number>();
    const placeholderMessages: ChatMessage[] = [];

    for (const model of targetModels) {
      const responseId = uid("r");
      responseIdByModelId.set(model.id, responseId);
      const startedAtMs = performance.now();
      startedAtMsByModelId.set(model.id, startedAtMs);
      placeholderMessages.push({
        id: responseId,
        sessionId: activeSessionId,
        councilType,
        role: "model",
        modelId: model.id,
        createdAtIso: nowIso(),
        text: "",
        verdict: "unmarked",
      });
    }

    const finalResponseId = mode === "council" ? uid("final") : undefined;
    const finalMessage: ChatMessage | undefined =
      mode === "council" && finalResponseId
        ? {
            id: finalResponseId,
            sessionId: activeSessionId,
            councilType,
            role: "model",
            modelId: finalModelId,
            createdAtIso: nowIso(),
            text: "Processing final answer…",
            verdict: "unmarked",
          }
        : undefined;

    set((state) => ({
      models: state.models.map((m) => {
        const startedAtMs = startedAtMsByModelId.get(m.id);
        if (startedAtMs === undefined) return m;
        return {
          ...m,
          status: "processing",
          metrics: {
            tokens: 0,
            startedAtMs,
          },
        };
      }),
      messages: [
        ...state.messages,
        userMessage,
        ...placeholderMessages,
        ...(finalMessage ? [finalMessage] : []),
      ],
    }));

    // Buffered streaming appends to avoid re-rendering on every token.
    const pendingByMessageId = new Map<string, string>();
    let rafId: number | null = null;

    const flushPending = () => {
      rafId = null;
      if (pendingByMessageId.size === 0) return;
      const chunksById = new Map(pendingByMessageId);
      pendingByMessageId.clear();
      useCouncilStore.setState((s) => ({
        messages: s.messages.map((m) => {
          const add = chunksById.get(m.id);
          if (!add) return m;
          return { ...m, text: (m.text || "") + add };
        }),
      }));
    };

    const bufferAppend = (messageId: string, chunk: string) => {
      if (!chunk) return;
      pendingByMessageId.set(
        messageId,
        (pendingByMessageId.get(messageId) || "") + chunk
      );
      if (rafId === null) rafId = requestAnimationFrame(flushPending);
    };

    // In council mode, stream answers in parallel, then stream final.
    if (mode === "council") {
      if (!finalResponseId) return;

      const history = buildCouncilHistory(priorMessages, activeSessionId, finalModelId);

      (async () => {
        try {
          const ragSpec = get().rag.enabled && get().rag.directoryPath.trim()
            ? { enabled: true, directoryPath: get().rag.directoryPath.trim() }
            : undefined;

          const webSpec = webEnabled ? { enabled: true } : undefined;

          const tags = targetModels
            .map((m) => (m.ollamaModel ?? "").trim())
            .filter(Boolean);

          const startRes = await fetch(`${streamBase}/stream/start/`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              sessionId: activeSessionId,
              prompt: trimmed,
              models: tags,
              history,
              image: hasImage ? imageDataUrl : undefined,
              rag: ragSpec,
              web: webSpec,
            }),
          });

          const startPayload = await startRes.json().catch(() => null);
          if (!startRes.ok || !startPayload?.id) {
            const details = startPayload?.details || startPayload?.error || `HTTP ${startRes.status}`;
            throw new Error(details);
          }

          // Stamp DB timestamp/id on the user message (best-effort).
          try {
            const userDbId: string = typeof startPayload?.userMessage?.id === "string" ? startPayload.userMessage.id : "";
            const userCreatedAtIso: string =
              typeof startPayload?.userMessage?.createdAtIso === "string" ? startPayload.userMessage.createdAtIso : "";
            if (userDbId || userCreatedAtIso) {
              useCouncilStore.setState((s) => ({
                messages: s.messages.map((m) =>
                  m.id === userMessage.id
                    ? {
                        ...m,
                        ...(userDbId ? { dbId: userDbId } : {}),
                        ...(userCreatedAtIso ? { createdAtIso: userCreatedAtIso } : {}),
                      }
                    : m
                ),
              }));
            }
          } catch {
            // ignore
          }

          // Clear the "Processing final answer…" placeholder once final stage begins.
          const es = new EventSource(`${streamBase}/stream/?id=${encodeURIComponent(startPayload.id)}`);

          const modelIdByTag = new Map<string, string>();
          for (const m of targetModels) {
            const tag = (m.ollamaModel ?? "").trim();
            if (tag) modelIdByTag.set(tag, m.id);
          }

          let answerEnds = 0;
          let finalEnded = false;

          es.addEventListener("start", (evt) => {
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              if (data?.model === finalModelId && data?.stage === "final") {
                const bestModelTag: string = typeof data?.bestModel === "string" ? data.bestModel : "";
                const synthModelTag: string = typeof data?.synthModel === "string" ? data.synthModel : "";

                const bestModelId = bestModelTag ? modelIdByTag.get(bestModelTag) : undefined;
                const bestModelName = bestModelId
                  ? targetModels.find((m) => m.id === bestModelId)?.name ?? bestModelTag
                  : bestModelTag || undefined;

                useCouncilStore.setState((s) => ({
                  messages: s.messages.map((m) =>
                    m.id === finalResponseId
                      ? {
                          ...m,
                          text: "",
                          ...(bestModelTag
                            ? {
                                bestModelTag,
                                ...(bestModelId ? { bestModelId } : {}),
                                ...(bestModelName ? { bestModelName } : {}),
                              }
                            : {}),
                          ...(synthModelTag ? { synthModelTag } : {}),
                        }
                      : m
                  ),
                }));
              }
            } catch {
              // ignore
            }
          });

          es.addEventListener("token", (evt) => {
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              const stage = data?.stage;
              const token: string = data?.token || "";
              if (!token) return;

              if (data?.model === finalModelId && stage === "final") {
                bufferAppend(finalResponseId, token);
                return;
              }

              const tag: string = data?.model || "";
              const modelId = modelIdByTag.get(tag);
              if (!modelId) return;
              const responseId = responseIdByModelId.get(modelId);
              if (!responseId) return;
              bufferAppend(responseId, token);

              useCouncilStore.setState((s) => ({
                models: s.models.map((m) =>
                  m.id === modelId
                    ? {
                        ...m,
                        metrics: {
                          ...m.metrics,
                          tokens: (m.metrics.tokens ?? 0) + 1,
                          firstTokenAtMs: m.metrics.firstTokenAtMs ?? performance.now(),
                        },
                      }
                    : m
                ),
              }));
            } catch {
              // ignore
            }
          });

          es.addEventListener("synth_error", (evt) => {
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              const msg: string = data?.message || "Deep reasoning synthesis failed";
              if (data?.model === finalModelId && data?.stage === "final") {
                useCouncilStore.setState((s) => ({
                  messages: s.messages.map((m) =>
                    m.id === finalResponseId && !m.text.trim().length ? { ...m, text: String(msg) } : m
                  ),
                }));
                get().setDeepReasoningStatus("error", msg);
              }
            } catch {
              // ignore
            }
          });

          es.addEventListener("end", (evt) => {
            try {
              const data = JSON.parse((evt as MessageEvent).data);
              const stage = data?.stage;
              const ok: boolean = Boolean(data?.ok);

              const dbMessageId: string = typeof data?.dbMessageId === "string" ? data.dbMessageId : "";
              const dbCreatedAtIso: string = typeof data?.createdAtIso === "string" ? data.createdAtIso : "";

              if (data?.model === finalModelId && stage === "final") {
                finalEnded = true;

                // Some backends only include bestModel/synthModel on end.
                try {
                  const bestModelTag: string = typeof data?.bestModel === "string" ? String(data.bestModel) : "";
                  const synthModelTag: string = typeof data?.synthModel === "string" ? String(data.synthModel) : "";

                  if (bestModelTag || synthModelTag) {
                    const bestModelId = bestModelTag ? modelIdByTag.get(bestModelTag) : undefined;
                    const bestModelName = bestModelId
                      ? targetModels.find((m) => m.id === bestModelId)?.name ?? bestModelTag
                      : bestModelTag || undefined;

                    useCouncilStore.setState((s) => ({
                      messages: s.messages.map((m) =>
                        m.id === finalResponseId
                          ? {
                              ...m,
                              ...(bestModelTag
                                ? {
                                    bestModelTag,
                                    ...(bestModelId ? { bestModelId } : {}),
                                    ...(bestModelName ? { bestModelName } : {}),
                                  }
                                : {}),
                              ...(synthModelTag ? { synthModelTag } : {}),
                            }
                          : m
                      ),
                    }));
                  }
                } catch {
                  // ignore
                }

                if (dbMessageId || dbCreatedAtIso) {
                  useCouncilStore.setState((s) => ({
                    messages: s.messages.map((m) =>
                      m.id === finalResponseId
                        ? {
                            ...m,
                            ...(dbMessageId ? { dbId: dbMessageId } : {}),
                            ...(dbCreatedAtIso ? { createdAtIso: dbCreatedAtIso } : {}),
                          }
                        : m
                    ),
                  }));
                }

                if (!ok) {
                  useCouncilStore.setState((s) => ({
                    messages: s.messages.map((m) =>
                      m.id === finalResponseId && !m.text.trim().length
                        ? {
                            ...m,
                            text:
                              "Error producing final answer.\n" +
                              "- Ensure Ollama is running: brew services start ollama\n",
                          }
                        : m
                    ),
                  }));
                }
              } else if (stage === "answer") {
                answerEnds += 1;

                const tag: string = data?.model || "";
                const modelId = modelIdByTag.get(tag);
                if (modelId) {
                  const responseId = responseIdByModelId.get(modelId);

                  if (responseId && (dbMessageId || dbCreatedAtIso)) {
                    useCouncilStore.setState((s) => ({
                      messages: s.messages.map((m) =>
                        m.id === responseId
                          ? {
                              ...m,
                              ...(dbMessageId ? { dbId: dbMessageId } : {}),
                              ...(dbCreatedAtIso ? { createdAtIso: dbCreatedAtIso } : {}),
                            }
                          : m
                      ),
                    }));
                  }

                  if (responseId && !ok) {
                    useCouncilStore.setState((s) => ({
                      messages: s.messages.map((m) =>
                        m.id === responseId && !m.text.trim().length
                          ? {
                              ...m,
                              text:
                                "Error talking to local model.\n" +
                                "- Ensure Ollama is running: brew services start ollama\n\n" +
                                (data?.error || "Model failed"),
                            }
                          : m
                      ),
                    }));
                  }

                  useCouncilStore.setState((s) => ({
                    models: s.models.map((m) =>
                      m.id === modelId
                        ? {
                            ...m,
                            status: ok ? "completed" : "error",
                            metrics: {
                              ...m.metrics,
                              completedAtMs: performance.now(),
                            },
                          }
                        : m
                    ),
                  }));
                }
              }

              if (answerEnds >= tags.length && finalEnded) {
                es.close();
              }
            } catch {
              // ignore
            }
          });

          es.onerror = () => {
            // Browser will retry by default; we don't want duplicate runs.
            es.close();
            useCouncilStore.setState((s) => ({
              messages: s.messages.map((m) =>
                m.id === finalResponseId
                  ? {
                      ...m,
                      text:
                        "Streaming connection failed.\n" +
                        "- Refresh the page and try again\n" +
                        "- Ensure the backend is running on :8000\n",
                    }
                  : m
              ),
            }));
          };
        } catch (err) {
          const message = err instanceof Error ? err.message : String(err);
          useCouncilStore.setState((s) => ({
            messages: s.messages.map((msg) =>
              msg.id === finalResponseId
                ? {
                    ...msg,
                    text:
                      "Error producing final answer.\n" +
                      "- Ensure Ollama is running: brew services start ollama\n\n" +
                      message,
                  }
                : msg
            ),
          }));
        }
      })();

      return;
    }

    // Non-council mode: stream a single model (or selected model) via SSE.
    (async () => {
      await Promise.all(
        targetModels.map(async (model) => {
          const responseId = responseIdByModelId.get(model.id);
          const startedAtMs = startedAtMsByModelId.get(model.id) ?? performance.now();
          if (!responseId) return;

          const tag = (model.ollamaModel ?? "").trim();
          if (!tag) {
            useCouncilStore.setState((s) => ({
              messages: s.messages.map((msg) =>
                msg.id === responseId
                  ? {
                      ...msg,
                      text: "Error: model is missing its ollamaModel tag.",
                    }
                  : msg
              ),
              models: s.models.map((m) =>
                m.id === model.id
                  ? {
                      ...m,
                      status: "error",
                      metrics: {
                        ...m.metrics,
                        completedAtMs: performance.now(),
                      },
                    }
                  : m
              ),
            }));
            return;
          }

          try {
            const ragSpec = get().rag.enabled && get().rag.directoryPath.trim()
              ? { enabled: true, directoryPath: get().rag.directoryPath.trim() }
              : undefined;

            const webSpec = webEnabled ? { enabled: true } : undefined;

            const history = buildSingleModelHistory(
              priorMessages,
              activeSessionId,
              model.id,
              tag
            );

            const headers: Record<string,string> = { "Content-Type": "application/json" };
            if (get().authToken) headers.Authorization = `Bearer ${get().authToken}`;
            const startRes = await fetch("/api/chat/stream/start/", {
              method: "POST",
              headers,
              body: JSON.stringify({
                prompt: trimmed,
                model: tag,
                history,
                image: hasImage ? imageDataUrl : undefined,
                rag: ragSpec,
                web: webSpec,
              }),
            });
            const startPayload = await startRes.json().catch(() => null);
            if (!startRes.ok || !startPayload?.id) {
              const details = startPayload?.details || startPayload?.error || `HTTP ${startRes.status}`;
              throw new Error(details);
            }

            // Clear placeholder and stream.
            useCouncilStore.setState((s) => ({
              messages: s.messages.map((m) => (m.id === responseId ? { ...m, text: "" } : m)),
            }));

            await new Promise<void>((resolve, reject) => {
              const es = new EventSource(`/api/chat/stream/?id=${encodeURIComponent(startPayload.id)}`);

              es.addEventListener("token", (evt) => {
                try {
                  const data = JSON.parse((evt as MessageEvent).data);
                  const token: string = data?.token || "";
                  if (!token) return;
                  bufferAppend(responseId, token);
                  useCouncilStore.setState((s) => ({
                    models: s.models.map((m) =>
                      m.id === model.id
                        ? {
                            ...m,
                            metrics: {
                              ...m.metrics,
                              tokens: (m.metrics.tokens ?? 0) + 1,
                              firstTokenAtMs: m.metrics.firstTokenAtMs ?? performance.now(),
                            },
                          }
                        : m
                    ),
                  }));
                } catch {
                  // ignore
                }
              });

              es.addEventListener("end", (evt) => {
                try {
                  const data = JSON.parse((evt as MessageEvent).data);
                  const ok: boolean = Boolean(data?.ok);
                  if (!ok) {
                    useCouncilStore.setState((s) => ({
                      messages: s.messages.map((m) =>
                        m.id === responseId && !m.text.trim().length
                          ? {
                              ...m,
                              text:
                                "Error talking to local model.\n" +
                                "- Ensure Ollama is running: brew services start ollama\n\n" +
                                (data?.error || "Model failed") +
                                (data?.details ? `\n\n${data.details}` : ""),
                            }
                          : m
                      ),
                    }));
                  }

                  useCouncilStore.setState((s) => ({
                    models: s.models.map((m) =>
                      m.id === model.id
                        ? {
                            ...m,
                            status: ok ? "completed" : "error",
                            metrics: {
                              ...m.metrics,
                              completedAtMs: performance.now(),
                            },
                          }
                        : m
                    ),
                  }));

                  es.close();
                  resolve();
                } catch (e) {
                  es.close();
                  reject(e);
                }
              });

              es.onerror = () => {
                es.close();
                reject(new Error("Streaming connection failed"));
              };
            });
          } catch (err) {
            const message = err instanceof Error ? err.message : String(err);
            useCouncilStore.setState((s) => ({
              messages: s.messages.map((msg) =>
                msg.id === responseId
                  ? {
                      ...msg,
                      text:
                        "Error talking to local model.\n" +
                        "- Ensure Ollama is running: brew services start ollama\n" +
                        "- Then refresh the page\n\n" +
                        message,
                    }
                  : msg
              ),
              models: s.models.map((m) =>
                m.id === model.id
                  ? {
                      ...m,
                      status: "error",
                      metrics: {
                        ...m.metrics,
                        completedAtMs: performance.now(),
                      },
                    }
                  : m
              ),
            }));
          }
        })
      );
    })();
      },

      regenerateLastPrompt: () => {
    const { activeSessionId } = get();
    const sessionMessages = get().messages.filter((m) => m.sessionId === activeSessionId);
    const lastUser = [...sessionMessages].reverse().find((m) => m.role === "user");
    if (!lastUser) return;
    get().sendUserMessage(lastUser.text);
      },

      markVerdict: (messageId, verdict) =>
        set((state) => ({
          messages: state.messages.map((m) =>
            m.id === messageId ? { ...m, verdict } : m
          ),
        })),
    }),
    {
      name: "pakna-council-store",
      // Persist RAG state and UI view. Do NOT persist `user` because it is
      // derived from the currently valid auth token via /api/auth/me and can
      // otherwise get out of sync (e.g., refresh showing a stale user).
      partialize: (state: CouncilState) =>
        ({
          rag: {
            enabled: state.rag.enabled,
            directoryPath: state.rag.directoryPath,
            indexedFiles: state.rag.indexedFiles,
          },
          view: state.view,
        }) as any,
      merge: (persistedState: any, currentState: CouncilState) => {
        const persistedRag = persistedState?.rag as Partial<RAGState> | undefined;
        const persistedView = persistedState?.view as typeof currentState.view | undefined;

        const resolvedView = persistedView ?? currentState.view;

        return {
          ...currentState,
          view: resolvedView,
          rag: {
            ...currentState.rag,
            ...(persistedRag ?? {}),
            indexing: false,
            error: null,
          },
        };
      },
      onRehydrateStorage: () => (state: any) => {
        try {
          state?.setHasHydrated(true);
        } catch {
          // ignore
        }
        // Run auth initialization after rehydration to avoid races where
        // rehydration overwrites the freshly-fetched /me user.
        try {
          const init = state?.initAuth;
          if (init) void init();
        } catch {
          // ignore
        }
      },
    } as any
  )
);

// Expose store for non-React modules (e.g., services) to read auth token without circular imports
if (typeof window !== "undefined") {
  (window as any).__PAKNA_STORE__ = useCouncilStore;
}

function buildMockAnswer(modelName: string, prompt: string): string {
  const header = `${modelName} summary:`;
  const bullets = [
    `Interpreting prompt: "${prompt.slice(0, 120)}${prompt.length > 120 ? "…" : ""}"`,
    "Key risks: missing context, unverified assumptions.",
    "Recommendation: request constraints, then propose a structured plan.",
  ];
  const footer = "Next: provide acceptance criteria and data sources.";
  return [header, "", ...bullets.map((b) => `- ${b}`), "", footer].join("\n");
}

function simulateStreaming(modelId: string, messageId: string, fullText: string): void {
  const words = fullText.split(/(\s+)/);
  let index = 0;
  let firstTokenMarked = false;

  const tick = () => {
    const state = useCouncilStore.getState();
    const model = state.models.find((m) => m.id === modelId);
    if (!model) return;

    if (!firstTokenMarked) {
      const firstTokenAtMs = performance.now();
      firstTokenMarked = true;
      useCouncilStore.setState({
        models: state.models.map((m) =>
          m.id === modelId
            ? {
                ...m,
                metrics: {
                  ...m.metrics,
                  firstTokenAtMs,
                },
              }
            : m
        ),
      });
    }

    const chunk = words.slice(index, index + 6).join("");
    index += 6;

    useCouncilStore.setState((s) => ({
      messages: s.messages.map((msg) =>
        msg.id === messageId ? { ...msg, text: msg.text + chunk } : msg
      ),
      models: s.models.map((m) =>
        m.id === modelId
          ? {
              ...m,
              metrics: {
                ...m.metrics,
                tokens: m.metrics.tokens + Math.max(1, chunk.trim().split(/\s+/).length),
              },
            }
          : m
      ),
    }));

    if (index >= words.length) {
      const endMs = performance.now();
      const doneState = useCouncilStore.getState();
      useCouncilStore.setState({
        models: doneState.models.map((m) =>
          m.id === modelId
            ? {
                ...m,
                status: "completed",
                metrics: {
                  ...m.metrics,
                  completedAtMs: endMs,
                },
              }
            : m
        ),
      });
      return;
    }

    window.setTimeout(tick, 120 + Math.random() * 120);
  };

  window.setTimeout(tick, 250 + Math.random() * 250);
}
