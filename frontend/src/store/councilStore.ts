import { create } from "zustand";

import { defaultModels, defaultSessions } from "../mockData";
import type {
  ChatMessage,
  ChatSession,
  CouncilMode,
  CouncilModel,
  Verdict,
} from "../types";

function nowIso(): string {
  return new Date().toISOString();
}

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(16).slice(2)}-${Date.now()}`;
}

type HistoryItem = { role: "user" | "model"; text: string; model?: string };

function buildCouncilHistory(messages: ChatMessage[], sessionId: string): HistoryItem[] {
  const sessionMessages = messages.filter((m) => m.sessionId === sessionId);
  const relevant = sessionMessages.filter(
    (m) => m.role === "user" || (m.role === "model" && m.modelId === "council_final")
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
};

type CouncilState = {
  mode: CouncilMode;
  sessions: ChatSession[];
  activeSessionId: string;
  models: CouncilModel[];
  messages: ChatMessage[];
  selectedModelId: string;
  rag: RAGState;

  createSession: () => void;
  setActiveSessionId: (id: string) => void;
  setMode: (mode: CouncilMode) => void;
  setSelectedModelId: (modelId: string) => void;
  toggleRag: () => void;
  setRagDirectoryPath: (path: string) => void;
  addIndexedFile: (name: string, sizeBytes: number) => void;

  sendUserMessage: (text: string) => void;
  regenerateLastPrompt: () => void;
  markVerdict: (messageId: string, verdict: Verdict) => void;
};

const seedIndexedFiles: RAGState["indexedFiles"] = [
  { name: "contacts.txt", sizeBytes: 7320 },
  { name: "indexed_directories.json", sizeBytes: 1542 },
];

export const useCouncilStore = create<CouncilState>((set, get) => ({
  mode: "council",
  sessions: defaultSessions,
  activeSessionId: defaultSessions[0]?.id ?? "s-001",
  models: defaultModels,
  messages: [],
  selectedModelId: defaultModels[0]?.id ?? "qwen-awq",
  rag: {
    enabled: false,
    directoryPath: "",
    indexedFiles: seedIndexedFiles,
  },

  createSession: () => {
    const session: ChatSession = {
      id: uid("s"),
      title: "New session",
      createdAtIso: nowIso(),
    };
    set((state) => ({
      sessions: [session, ...state.sessions],
      activeSessionId: session.id,
    }));
  },

  setActiveSessionId: (id) => set({ activeSessionId: id }),
  setMode: (mode) => set({ mode }),
  setSelectedModelId: (modelId) => set({ selectedModelId: modelId }),

  toggleRag: () =>
    set((state) => ({ rag: { ...state.rag, enabled: !state.rag.enabled } })),

  setRagDirectoryPath: (path) =>
    set((state) => ({ rag: { ...state.rag, directoryPath: path } })),

  addIndexedFile: (name, sizeBytes) =>
    set((state) => ({
      rag: {
        ...state.rag,
        indexedFiles: [{ name, sizeBytes }, ...state.rag.indexedFiles],
      },
    })),

  sendUserMessage: (text) => {
    const trimmed = text.trim();
    if (!trimmed) return;

    const { activeSessionId, mode, selectedModelId } = get();

    const priorMessages = get().messages;

    const targetModels =
      mode === "council"
        ? get().models
        : get().models.filter((m) => m.id === selectedModelId);

    const userMessage: ChatMessage = {
      id: uid("m"),
      sessionId: activeSessionId,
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
            role: "model",
            modelId: "council_final",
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

    // In council mode, run internal deliberation (answers -> critiques/votes -> final).
    if (mode === "council") {
      if (!finalResponseId) return;

      const history = buildCouncilHistory(priorMessages, activeSessionId);

      (async () => {
        try {
          const tags = targetModels
            .map((m) => (m.ollamaModel ?? "").trim())
            .filter(Boolean);

          const res = await fetch("/api/council/", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ prompt: trimmed, models: tags, history }),
          });

          const payload = await res.json().catch(() => null);
          if (!res.ok || !payload) {
            const details = payload?.details || payload?.error || `HTTP ${res.status}`;
            throw new Error(details);
          }

          const answers: Array<any> = Array.isArray(payload.answers) ? payload.answers : [];
          const final: any = payload.final;
          const answerByTag = new Map<string, any>();
          for (const a of answers) {
            if (a && typeof a.model === "string") answerByTag.set(a.model, a);
          }

          // Update each model card from the returned answers.
          for (const model of targetModels) {
            const responseId = responseIdByModelId.get(model.id);
            const startedAtMs = startedAtMsByModelId.get(model.id) ?? performance.now();
            if (!responseId) continue;

            const tag = (model.ollamaModel ?? "").trim();
            const a = tag ? answerByTag.get(tag) : null;

            if (!tag || !a) {
              useCouncilStore.setState((s) => ({
                messages: s.messages.map((msg) =>
                  msg.id === responseId
                    ? { ...msg, text: "Error: missing model tag or answer." }
                    : msg
                ),
                models: s.models.map((m) =>
                  m.id === model.id
                    ? {
                        ...m,
                        status: "error",
                        metrics: { ...m.metrics, completedAtMs: performance.now() },
                      }
                    : m
                ),
              }));
              continue;
            }

            if (a.ok === false) {
              const msg = [a.error, a.hint, a.details].filter(Boolean).join("\n");
              useCouncilStore.setState((s) => ({
                messages: s.messages.map((m) =>
                  m.id === responseId
                    ? {
                        ...m,
                        text:
                          "Error talking to local model.\n" +
                          "- Ensure Ollama is running: brew services start ollama\n" +
                          "- Then refresh the page\n\n" +
                          (msg || "Model failed"),
                      }
                    : m
                ),
                models: s.models.map((m) =>
                  m.id === model.id
                    ? {
                        ...m,
                        status: "error",
                        metrics: { ...m.metrics, completedAtMs: performance.now() },
                      }
                    : m
                ),
              }));
              continue;
            }

            const textOut: string = a.text || "";
            const evalCount = Number(a.metrics?.evalCount ?? NaN);
            const tokens = Number.isFinite(evalCount)
              ? Math.max(1, evalCount)
              : Math.max(1, textOut.trim().split(/\s+/).filter(Boolean).length);

            const totalNs = Number(a.metrics?.totalDurationNs ?? NaN);
            const promptNs = Number(a.metrics?.promptEvalDurationNs ?? NaN);
            const completedAtMs = Number.isFinite(totalNs)
              ? startedAtMs + totalNs / 1_000_000
              : performance.now();
            const firstTokenAtMs = Number.isFinite(promptNs)
              ? startedAtMs + promptNs / 1_000_000
              : undefined;

            useCouncilStore.setState((s) => ({
              messages: s.messages.map((msg) =>
                msg.id === responseId ? { ...msg, text: textOut } : msg
              ),
              models: s.models.map((m) =>
                m.id === model.id
                  ? {
                      ...m,
                      status: "completed",
                      metrics: {
                        ...m.metrics,
                        tokens,
                        firstTokenAtMs: firstTokenAtMs ?? m.metrics.firstTokenAtMs,
                        completedAtMs,
                      },
                    }
                  : m
              ),
            }));
          }

          // Update the final answer message.
          const finalText =
            final?.ok === true
              ? (final.text as string)
              : "Council could not produce a final answer.";

          useCouncilStore.setState((s) => ({
            messages: s.messages.map((msg) =>
              msg.id === finalResponseId
                ? {
                    ...msg,
                    text: finalText || "",
                  }
                : msg
            ),
          }));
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

    // Call Django API (which calls local Ollama) per model in parallel.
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
            const history = buildSingleModelHistory(
              priorMessages,
              activeSessionId,
              model.id,
              tag
            );
            const res = await fetch("/api/chat/", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ prompt: trimmed, models: [tag], history }),
            });

            const payload = await res.json().catch(() => null);
            const result = payload?.results?.[0];

            if (!res.ok || !result) {
              const details = payload?.details || payload?.error || `HTTP ${res.status}`;
              throw new Error(details);
            }

            if (result.ok === false) {
              const msg = [result.error, result.hint, result.details]
                .filter(Boolean)
                .join("\n");
              throw new Error(msg || "Model failed");
            }

            const textOut: string = result.text || "";
            const evalCount = Number(result.metrics?.evalCount ?? NaN);
            const tokens = Number.isFinite(evalCount)
              ? Math.max(1, evalCount)
              : Math.max(1, textOut.trim().split(/\s+/).filter(Boolean).length);

            const totalNs = Number(result.metrics?.totalDurationNs ?? NaN);
            const promptNs = Number(result.metrics?.promptEvalDurationNs ?? NaN);
            const completedAtMs = Number.isFinite(totalNs)
              ? startedAtMs + totalNs / 1_000_000
              : performance.now();
            const firstTokenAtMs = Number.isFinite(promptNs)
              ? startedAtMs + promptNs / 1_000_000
              : undefined;

            useCouncilStore.setState((s) => ({
              messages: s.messages.map((msg) =>
                msg.id === responseId ? { ...msg, text: textOut } : msg
              ),
              models: s.models.map((m) =>
                m.id === model.id
                  ? {
                      ...m,
                      status: "completed",
                      metrics: {
                        ...m.metrics,
                        tokens,
                        firstTokenAtMs: firstTokenAtMs ?? m.metrics.firstTokenAtMs,
                        completedAtMs,
                      },
                    }
                  : m
              ),
            }));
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
}));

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
