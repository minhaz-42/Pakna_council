import { useEffect, useMemo, useRef, useState } from "react";
import { useCouncilStore } from "../store/councilStore";

export function Sidebar() {
  const {
    sessions,
    activeSessionId,
    setActiveSessionId,
    createSession,
    loadSessionsFromDb,
    models,
    selectedModelId,
    setSelectedModelId,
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

  const [collapsed, setCollapsed] = useState(false);
  const [ragExpanded, setRagExpanded] = useState(false);
  const [ragFilesExpanded, setRagFilesExpanded] = useState(false);

  const indexedFiles = useMemo(() => rag.indexedFiles, [rag.indexedFiles]);

  return (
    <aside
      className={
        "h-full border-r border-council-border bg-council-panel/70 backdrop-blur " +
        (collapsed ? "w-[72px]" : "w-[340px]")
      }
    >
      <div className="flex h-full min-h-0 flex-col">
        <div className="flex items-center justify-between px-4 py-3">
          <div className="text-sm font-semibold tracking-wide">Pakna Council</div>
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
                <div className="text-xs font-semibold uppercase tracking-widest text-council-muted">
                  Sessions
                </div>
                <button
                  className="rounded-md bg-council-blue px-2 py-1 text-xs font-semibold text-white"
                  onClick={createSession}
                >
                  + Chat
                </button>
              </div>
              <div className="flex flex-col gap-1">
                {sessions
                  .slice()
                  .sort((a, b) => Date.parse(b.createdAtIso) - Date.parse(a.createdAtIso))
                  .map((s) => {
                  const active = s.id === activeSessionId;
                  return (
                    <button
                      key={s.id}
                      onClick={() => setActiveSessionId(s.id)}
                      className={
                        "flex items-center justify-between rounded-md px-2 py-2 text-left text-sm " +
                        (active
                          ? "bg-white/10 text-council-text"
                          : "text-council-muted hover:bg-white/5 hover:text-council-text")
                      }
                    >
                      <span className="truncate">{s.title}</span>
                      <span className="ml-3 shrink-0 font-mono text-[11px] text-council-amber">
                        {new Date(s.createdAtIso).toLocaleString([], {
                          year: "numeric",
                          month: "short",
                          day: "2-digit",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </span>
                    </button>
                  );
                })}
              </div>
            </section>

            <section className="rounded-lg border border-council-border bg-black/20 p-3">
              <div className="mb-2 text-xs font-semibold uppercase tracking-widest text-council-muted">
                Models on Port
              </div>
              <label className="mb-2 block text-xs text-council-muted">Model selector</label>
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
            </section>

            <section className="rounded-lg border border-council-border bg-black/20 p-3">
              <div className="mb-3 flex items-center justify-between">
                <div className="text-xs font-semibold uppercase tracking-widest text-council-muted">
                  RAG
                </div>
                <button
                  onClick={toggleRag}
                  className={
                    "h-6 w-11 rounded-full border border-council-border p-0.5 transition " +
                    (rag.enabled ? "bg-council-blue" : "bg-black/30")
                  }
                  aria-label="Toggle RAG"
                >
                  <span
                    className={
                      "block h-5 w-5 rounded-full bg-white transition " +
                      (rag.enabled ? "translate-x-5" : "translate-x-0")
                    }
                  />
                </button>
              </div>

              <button
                type="button"
                onClick={() => setRagExpanded((v) => !v)}
                className={
                  "mt-1 flex w-full items-center justify-between rounded-md border border-council-border bg-black/20 px-2 py-2 text-left text-sm " +
                  (ragExpanded ? "text-council-text" : "text-council-muted hover:text-council-text")
                }
                aria-expanded={ragExpanded}
              >
                <span className="text-xs font-semibold uppercase tracking-widest">Settings</span>
                <span className="font-mono text-[11px]">{ragExpanded ? "-" : "+"}</span>
              </button>

              {ragExpanded ? (
                <div className="mt-3">
                  <label className="mb-1 block text-xs text-council-muted">Enter directory path for RAG</label>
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
            </section>
          </div>
        )}
      </div>
    </aside>
  );
}
