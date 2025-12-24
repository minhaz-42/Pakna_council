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

  sendUserMessage: (text: string, imageDataUrl?: string) => void;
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

  sendUserMessage: (text, imageDataUrl) => {
    let trimmed = text.trim();
    const hasImage = Boolean(imageDataUrl && imageDataUrl.trim().length);
    if (!trimmed && hasImage) {
      trimmed = "Describe this image.";
    }
    if (!trimmed && !hasImage) return;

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

      const history = buildCouncilHistory(priorMessages, activeSessionId);

      (async () => {
        try {
          const tags = targetModels
            .map((m) => (m.ollamaModel ?? "").trim())
            .filter(Boolean);

          const startRes = await fetch("/api/council/stream/start/", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              prompt: trimmed,
              models: tags,
              history,
              image: hasImage ? imageDataUrl : undefined,
            }),
          });

          const startPayload = await startRes.json().catch(() => null);
          if (!startRes.ok || !startPayload?.id) {
            const details = startPayload?.details || startPayload?.error || `HTTP ${startRes.status}`;
            throw new Error(details);
          }

          // Clear the "Processing final answer…" placeholder once final stage begins.
          const es = new EventSource(`/api/council/stream/?id=${encodeURIComponent(startPayload.id)}`);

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
              if (data?.model === "council_final" && data?.stage === "final") {
                useCouncilStore.setState((s) => ({
                  messages: s.messages.map((m) =>
                    m.id === finalResponseId ? { ...m, text: "" } : m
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

              if (data?.model === "council_final" && stage === "final") {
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
                    ? { ...m, metrics: { ...m.metrics, tokens: (m.metrics.tokens ?? 0) + 1 } }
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

              if (data?.model === "council_final" && stage === "final") {
                finalEnded = true;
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
                              firstTokenAtMs: data?.metrics?.firstTokenAtMs ?? m.metrics.firstTokenAtMs,
                              completedAtMs: data?.metrics?.completedAtMs ?? performance.now(),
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
            const history = buildSingleModelHistory(
              priorMessages,
              activeSessionId,
              model.id,
              tag
            );

            const startRes = await fetch("/api/chat/stream/start/", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                prompt: trimmed,
                model: tag,
                history,
                image: hasImage ? imageDataUrl : undefined,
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
                        ? { ...m, metrics: { ...m.metrics, tokens: (m.metrics.tokens ?? 0) + 1 } }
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
                              firstTokenAtMs: data?.metrics?.firstTokenAtMs ?? m.metrics.firstTokenAtMs,
                              completedAtMs: data?.metrics?.completedAtMs ?? performance.now(),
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
