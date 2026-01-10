import { useEffect, useMemo, useRef, useState } from "react";
import { useCouncilStore } from "../store/councilStore";

export function Sidebar() {
  const {
    sessions,
    activeSessionId,
    setActiveSessionId,
    createSession,
    toggleSessionStar,
    loadSessionsFromDb,
    loadMessagesFromDb,
    models,
    selectedModelId,
    setSelectedModelId,
    messages,
    councilType,
    setView,
    rag,
    toggleRag,
    setRagDirectoryPath,
    indexRagDirectory,
  } = useCouncilStore();

  const didAutoIndex = useRef(false);

  const didHydrateDb = useRef(false);

  useEffect(() => {
    if (didHydrateDb.current) return;
    didHydrateDb.current = true;
    void loadSessionsFromDb();
  }, [loadSessionsFromDb]);

  useEffect(() => {
    if (didAutoIndex.current) return;
    if (!rag.enabled) return;
    if (!rag.directoryPath.trim()) return;
    didAutoIndex.current = true;
    void indexRagDirectory();
  }, [rag.enabled, rag.directoryPath, indexRagDirectory]);

  useEffect(() => {
    if (rag.enabled) return;
    setRagExpanded(false);
    setRagFilesExpanded(false);
  }, [rag.enabled]);

  const [collapsed, setCollapsed] = useState(false);
  const [ragExpanded, setRagExpanded] = useState(false);
  const [ragFilesExpanded, setRagFilesExpanded] = useState(false);

  const indexedFiles = useMemo(() => rag.indexedFiles, [rag.indexedFiles]);

  // Session filter & show-more state
  const [sessionQuery, setSessionQuery] = useState("");
  const [showAllSessions, setShowAllSessions] = useState(false);
  const sessionLimit = 8;

  // Deduplicate sessions by id, keep the newest/first occurrence.
  const deduped = (() => {
    const seen = new Set<string>();
    const out: typeof sessions = [];
    const sorted = sessions
      .slice()
      .sort((a, b) => {
        const as = Boolean(a.starred);
        const bs = Boolean(b.starred);
        if (as !== bs) return as ? -1 : 1;
        return Date.parse(b.createdAtIso) - Date.parse(a.createdAtIso);
      });
    for (const s of sorted) {
      if (!s || !s.id) continue;
      if (seen.has(s.id)) continue;
      seen.add(s.id);
      out.push(s);
    }
    return out;
  })();

  const filteredSessions = deduped.filter((s) => (s.title || "").toLowerCase().includes(sessionQuery.trim().toLowerCase()));

  const displaySessions = showAllSessions ? filteredSessions : filteredSessions.slice(0, sessionLimit);

  const setView = useCouncilStore((s) => s.setView);

  return (
    <aside
      className={
        "relative h-full border-r border-council-border bg-council-panel/70 backdrop-blur " +
        (collapsed ? "w-[72px]" : "w-[340px]")
      }
    >
      <div className="flex h-full min-h-0 flex-col">
        <div className="flex items-center justify-between px-4 py-3">
          <div className="flex items-center gap-3">
            <button
              aria-label="Back to landing"
              className="p-1 rounded hover:bg-council-blue/10 focus:outline-none focus:ring-2 focus:ring-council-blue text-council-muted z-30 cursor-pointer"
              onClick={() => {
                setView("landing");
              }}
            >
              <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 19l-7-7m0 0l7-7m-7 7h18" />
              </svg>
            </button>

            <div className="flex flex-col">
              <div className="text-sm font-semibold tracking-wide">Pakna Council</div>
            </div>
          </div>

          <button
            className="rounded-md border border-council-border px-2 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? ">" : "<"}
          </button>
        </div>

        {!collapsed && (
          <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-4 pb-4">
            <section className="rounded-lg border border-council-border bg-black/20 p-3">
              <div className="mb-2 flex items-center justify-between">
                <div className="text-xs font-semibold uppercase tracking-widest text-council-muted">Sessions</div>
                <div className="flex items-center gap-2">
                  <button
                    className="rounded-md bg-council-blue px-2 py-1 text-xs font-semibold text-white"
                    onClick={createSession}
                    type="button"
                  >
                    + Chat
                  </button>
                </div>
              </div>

              <div className="mb-3">
                <label className="mb-2 block text-xs text-council-muted">Model</label>
                <div className="flex items-center gap-2">
                  <select
                    value={selectedModelId}
                    onChange={(e) => setSelectedModelId(e.target.value)}
                    className="w-full rounded-md border border-council-border bg-black/30 px-2 py-2 text-sm"
                  >
                    {models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                  </select>

                  <div className="flex items-center gap-2 rounded-md border border-council-border bg-black/20 px-2 py-1">
                    <span className="text-xs font-semibold uppercase tracking-widest text-council-muted">RAG</span>
                    <button
                      onClick={toggleRag}
                      className={
                        "h-6 w-11 rounded-full border border-council-border p-0.5 transition " +
                        (rag.enabled ? "bg-council-blue" : "bg-black/30")
                      }
                      aria-label="Toggle RAG"
                      title={rag.enabled ? "RAG on" : "RAG off"}
                      type="button"
                    >
                      <span
                        className={
                          "block h-5 w-5 rounded-full bg-white transition " +
                          (rag.enabled ? "translate-x-5" : "translate-x-0")
                        }
                      />
                    </button>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => setRagExpanded((v) => !v)}
                  disabled={!rag.enabled}
                  className={
                    "mt-2 flex w-full items-center justify-between rounded-md border border-council-border bg-black/20 px-2 py-2 text-left text-sm " +
                    (!rag.enabled
                      ? "text-council-muted opacity-50 cursor-not-allowed"
                      : ragExpanded
                        ? "text-council-text"
                        : "text-council-muted hover:text-council-text")
                  }
                  aria-expanded={ragExpanded}
                  title={!rag.enabled ? "Enable RAG to index" : ragExpanded ? "Hide RAG indexing" : "Show RAG indexing"}
                >
                  <span className="text-xs font-semibold uppercase tracking-widest">RAG indexing</span>
                  <span className="font-mono text-[11px]">{ragExpanded ? "-" : "+"}</span>
                </button>
              </div>

              {ragExpanded ? (
                <div className="mb-3">
                  <label className="mb-1 block text-xs text-council-muted">RAG indexing</label>
                  <div className="flex gap-2">
                    <input
                      value={rag.directoryPath}
                      onChange={(e) => setRagDirectoryPath(e.target.value)}
                      placeholder="/path/to/docs"
                      className="flex-1 rounded-md border border-council-border bg-black/30 px-2 py-2 text-sm"
                    />
                    <button
                      className="rounded-md border border-council-border px-3 py-2 text-sm hover:bg-white/5"
                      onClick={() => {
                        if (!rag.directoryPath.trim()) return;
                        void indexRagDirectory();
                      }}
                      disabled={rag.indexing}
                      type="button"
                    >
                      {rag.indexing ? "Indexing…" : "Add"}
                    </button>
                  </div>

                  {rag.error ? (
                    <div className="mt-2 text-xs text-council-amber">{rag.error}</div>
                  ) : null}

                  <button
                    type="button"
                    onClick={() => setRagFilesExpanded((v) => !v)}
                    className={
                      "mt-3 flex w-full items-center justify-between rounded-md border border-council-border bg-black/20 px-2 py-2 text-left text-sm " +
                      (ragFilesExpanded ? "text-council-text" : "text-council-muted hover:text-council-text")
                    }
                    aria-expanded={ragFilesExpanded}
                  >
                    <span className="text-xs font-semibold uppercase tracking-widest">
                      Indexed files ({indexedFiles.length})
                    </span>
                    <span className="font-mono text-[11px]">{ragFilesExpanded ? "-" : "+"}</span>
                  </button>

                  {ragFilesExpanded ? (
                    <div className="mt-2 flex flex-col gap-1">
                      {indexedFiles.length === 0 ? (
                        <div className="rounded-md border border-council-border bg-black/20 px-2 py-2 text-xs text-council-muted">
                          No indexed files yet.
                        </div>
                      ) : (
                        indexedFiles.map((f) => (
                          <div
                            key={f.name}
                            className="flex items-center justify-between rounded-md border border-council-border bg-black/20 px-2 py-2"
                          >
                            <span className="truncate text-sm">{f.name}</span>
                            <span className="ml-3 shrink-0 font-mono text-[11px] text-council-muted">
                              {f.sizeBytes} bytes
                            </span>
                          </div>
                        ))
                      )}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {/* Search + filter */}
              <div className="mb-3 flex items-center gap-2">
                <input
                  aria-label="Search sessions"
                  value={sessionQuery}
                  onChange={(e) => setSessionQuery(e.target.value)}
                  placeholder="Search sessions"
                  className="flex-1 rounded-md border border-council-border bg-black/10 px-2 py-2 text-sm text-council-muted placeholder:text-council-muted focus:outline-none focus:ring-2 focus:ring-council-blue"
                />
                {sessionQuery ? (
                  <button
                    aria-label="Clear session search"
                    onClick={() => setSessionQuery("")}
                    className="rounded-md px-2 py-1 text-xs text-council-muted hover:text-council-text"
                  >
                    Clear
                  </button>
                ) : null}
              </div>

              <div className="flex flex-col gap-2">
                {displaySessions.length === 0 ? (
                  <div className="rounded-md border border-council-border bg-black/20 px-3 py-2 text-xs text-council-muted">No sessions match your search.</div>
                ) : (
                  displaySessions.map((s) => {
                    const active = s.id === activeSessionId;
                    const isMath = /math/i.test(s.title || "");
                    const isVision = /vision\s*pipeline/i.test(s.title || "");
                    const formatted = new Date(s.createdAtIso).toLocaleString([], {
                      year: "numeric",
                      month: "short",
                      day: "2-digit",
                      hour: "2-digit",
                      minute: "2-digit",
                    });

                    return (
                      <button
                        key={s.id}
                        onClick={() => {
                          // Ensure we set the active session, fetch messages and switch to chat view
                          setActiveSessionId(s.id);
                          try { loadMessagesFromDb(s.id); } catch {}
                          setView("chat");
                        }}
                        aria-current={active ? "true" : undefined}
                        title={s.title}
                        className={
                          "flex items-start justify-between rounded-md border px-3 py-2 text-left text-sm transition-colors duration-150 " +
                          (active
                            ? "border-council-blue/40 bg-white/10 text-council-text"
                            : "border-transparent text-council-muted hover:bg-white/5 hover:text-council-text")
                        }
                      >
                        <div className="min-w-0">
                          <div className="text-sm font-medium truncate">{s.title}</div>
                          <div className="text-xs text-council-muted mt-0.5">{formatted}</div>
                          {/* Last message preview (if loaded) */}
                          {(() => {
                            const last = messages
                              .filter((m) => m.sessionId === s.id && (m.councilType ?? "general") === (councilType ?? "general"))
                              .sort((a, b) => Date.parse(b.createdAtIso) - Date.parse(a.createdAtIso))[0];
                            if (last) {
                              const snippet = (last.text || "").replace(/\s+/g, " ").trim().slice(0, 120);
                              return <div className="text-xs text-council-muted mt-1 truncate">{snippet}</div>;
                            }
                            return null;
                          })()}
                        </div>

                        <div className="ml-3 shrink-0 flex flex-col items-end">
                          <button
                            type="button"
                            aria-label={s.starred ? "Unstar session" : "Star session"}
                            title={s.starred ? "Unstar" : "Star"}
                            onClick={(e) => {
                              e.preventDefault();
                              e.stopPropagation();
                              toggleSessionStar(s.id);
                            }}
                            className={
                              "mb-1 inline-flex items-center justify-center rounded-md border px-2 py-1 text-xs transition-colors " +
                              (s.starred
                                ? "border-council-blue/40 bg-council-blue/10 text-council-blue"
                                : "border-council-border bg-black/10 text-council-muted hover:text-council-text")
                            }
                          >
                            <svg
                              className="h-4 w-4"
                              viewBox="0 0 24 24"
                              fill={s.starred ? "currentColor" : "none"}
                              stroke="currentColor"
                              strokeWidth="2"
                              aria-hidden="true"
                            >
                              <path
                                strokeLinecap="round"
                                strokeLinejoin="round"
                                d="M11.48 3.499a.9.9 0 011.04 0l2.647 1.922a.9.9 0 00.529.17h3.271a.9.9 0 01.529 1.63l-2.647 1.922a.9.9 0 00-.327 1.007l1.01 3.11a.9.9 0 01-1.386 1.007l-2.647-1.922a.9.9 0 00-1.058 0l-2.647 1.922a.9.9 0 01-1.386-1.007l1.01-3.11a.9.9 0 00-.327-1.007L4.504 7.221a.9.9 0 01.529-1.63h3.271a.9.9 0 00.529-.17L11.48 3.5z"
                              />
                            </svg>
                          </button>
                          <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold ${isMath ? "bg-rose-600 text-white" : "bg-council-blue text-white"}`}>
                            {isVision ? "VISION" : isMath ? "MATH" : "COUNCIL"}
                          </span>
                        </div>
                      </button>
                    );
                  })
                )}

                {/* Show more / Show less */}
                {filteredSessions.length > sessionLimit ? (
                  <div className="mt-2 text-center">
                    <button
                      onClick={() => setShowAllSessions((v) => !v)}
                      className="rounded-md px-3 py-2 text-sm text-council-muted hover:text-council-text"
                    >
                      {showAllSessions ? `Show fewer` : `Show more (${filteredSessions.length - sessionLimit} more)`}
                    </button>
                  </div>
                ) : null}
              </div>
            </section>
          </div>
        )}
      </div>
    </aside>
  );
}
