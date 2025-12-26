import { useMemo, useState } from "react";
import { useCouncilStore } from "../store/councilStore";
import type { ChatMessage, CouncilModel } from "../types";

function formatDay(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString([], { year: "numeric", month: "short", day: "2-digit" });
}

function formatTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function safeParseMs(iso: string): number {
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? ms : 0;
}

function displayNameForMessage(msg: ChatMessage, modelsById: Map<string, CouncilModel>): string {
  if (msg.role === "user") return "You";
  const id = (msg.modelId || "").trim();
  if (!id) return "Model";
  if (id === "council_final" || id === "math_council_final") return "Final";
  const m = modelsById.get(id);
  return m?.name || id;
}

export function ChatHistory() {
  const { activeSessionId, messages, councilType, models } = useCouncilStore();
  const [expandedByRoundId, setExpandedByRoundId] = useState<Record<string, boolean>>({});

  const modelsById = useMemo(() => {
    const map = new Map<string, CouncilModel>();
    for (const m of models) map.set(m.id, m);
    return map;
  }, [models]);

  const rounds = useMemo(() => {
    const sessionMessages = messages.filter(
      (m) => m.sessionId === activeSessionId && (m.councilType ?? "general") === councilType
    );

    const filtered = sessionMessages.filter((m) => {
      const txt = (m.text || "").trim();
      if (m.role === "model" && !txt) return false;
      if ((m.modelId === "council_final" || m.modelId === "math_council_final") && txt.startsWith("Processing")) {
        return false;
      }
      return true;
    });

    const sorted = filtered
      .slice()
      .sort((a, b) => {
        const t = safeParseMs(a.createdAtIso) - safeParseMs(b.createdAtIso);
        if (t !== 0) return t;
        const adb = (a.dbId || a.id || "").toString();
        const bdb = (b.dbId || b.id || "").toString();
        return adb.localeCompare(bdb);
      });

    type Round = {
      id: string;
      user: ChatMessage;
      models: ChatMessage[];
      final?: ChatMessage;
    };

    const out: Round[] = [];
    let current: Round | null = null;

    for (const m of sorted) {
      if (m.role === "user") {
        const id = (m.dbId || m.id || "").toString();
        current = { id, user: m, models: [] };
        out.push(current);
        continue;
      }

      if (!current) continue;
      if (m.role !== "model") continue;

      if (m.modelId === "council_final" || m.modelId === "math_council_final") {
        current.final = m;
      } else {
        current.models.push(m);
      }
    }

    return out;
  }, [messages, activeSessionId, councilType]);

  return (
    <section className="rounded-lg border border-council-border bg-black/20 p-3">
      <div className="mb-2 text-xs font-semibold uppercase tracking-widest text-council-muted">
        Chat History
      </div>

      {rounds.length === 0 ? (
        <div className="text-xs text-council-muted">No messages yet.</div>
      ) : (
        <div className="flex max-h-[340px] flex-col gap-2 overflow-y-auto pr-1">
          {(() => {
            let lastDay = "";
            return rounds.map((round) => {
              const day = formatDay(round.user.createdAtIso);
              const time = formatTime(round.user.createdAtIso);
              const showDay = day && day !== lastDay;
              if (showDay) lastDay = day;

              const roundKey = round.id;
              const expanded = Boolean(expandedByRoundId[roundKey]);

              const userPreview = (round.user.text || "").replace(/\s+/g, " ").trim();
              const finalPreview = (round.final?.text || "").replace(/\s+/g, " ").trim();

              return (
                <div key={roundKey} className="flex flex-col gap-1">
                  {showDay ? (
                    <div className="pt-2 text-[11px] font-semibold uppercase tracking-widest text-council-muted">
                      {day}
                    </div>
                  ) : null}

                  <button
                    type="button"
                    onClick={() =>
                      setExpandedByRoundId((s) => ({ ...s, [roundKey]: !Boolean(s[roundKey]) }))
                    }
                    className={
                      "rounded-md border border-council-border bg-black/20 px-2 py-2 text-left hover:bg-white/5 " +
                      (expanded ? "text-council-text" : "text-council-muted")
                    }
                    aria-expanded={expanded}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="truncate text-xs font-semibold text-council-text">
                        You
                        <span className="ml-2 font-normal text-council-muted">
                          ({round.models.length + (round.final ? 1 : 0)} replies)
                        </span>
                      </div>
                      <div className="shrink-0 font-mono text-[11px] text-council-muted">{time}</div>
                    </div>

                    <div className="mt-1 truncate text-xs text-council-muted">
                      {userPreview || "…"}
                    </div>

                    {finalPreview ? (
                      <div className="mt-1 truncate text-xs text-council-muted">
                        <span className="font-semibold">Final:</span> {finalPreview}
                      </div>
                    ) : null}

                    <div className="mt-1 font-mono text-[11px] text-council-muted">
                      {expanded ? "-" : "+"}
                    </div>
                  </button>

                  {expanded ? (
                    <div className="rounded-md border border-council-border bg-black/10 px-2 py-2">
                      <div className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-council-muted">
                        Messages
                      </div>
                      <div className="flex flex-col gap-2">
                        <div className="rounded-md border border-council-border bg-black/20 px-2 py-2">
                          <div className="mb-1 flex items-center justify-between">
                            <div className="text-xs font-semibold text-council-text">You</div>
                            <div className="font-mono text-[11px] text-council-muted">{time}</div>
                          </div>
                          <div className="whitespace-pre-wrap text-xs text-council-muted">{round.user.text}</div>
                        </div>

                        {round.models.map((m) => {
                          const who = displayNameForMessage(m, modelsById);
                          const t = formatTime(m.createdAtIso);
                          return (
                            <div key={m.dbId || m.id} className="rounded-md border border-council-border bg-black/20 px-2 py-2">
                              <div className="mb-1 flex items-center justify-between">
                                <div className="text-xs font-semibold text-council-text">{who}</div>
                                <div className="font-mono text-[11px] text-council-muted">{t}</div>
                              </div>
                              <div className="whitespace-pre-wrap text-xs text-council-muted">{m.text}</div>
                            </div>
                          );
                        })}

                        {round.final ? (
                          <div className="rounded-md border border-council-border bg-black/20 px-2 py-2">
                            <div className="mb-1 flex items-center justify-between">
                              <div className="text-xs font-semibold text-council-text">Final</div>
                              <div className="font-mono text-[11px] text-council-muted">
                                {formatTime(round.final.createdAtIso)}
                              </div>
                            </div>
                            <div className="whitespace-pre-wrap text-xs text-council-muted">{round.final.text}</div>
                          </div>
                        ) : null}
                      </div>
                    </div>
                  ) : null}
                </div>
              );
            });
          })()}
        </div>
      )}
    </section>
  );
}
