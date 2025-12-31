import { useState } from "react";
import { StatusDot } from "./StatusDot";
import type { ChatMessage, CouncilModel } from "../types";

function fmtMs(ms?: number): string {
  if (ms === undefined) return "—";
  return `${ms.toFixed(2)}s`;
}

function calcTtft(model: CouncilModel): number | undefined {
  const { startedAtMs, firstTokenAtMs } = model.metrics;
  if (startedAtMs === undefined || firstTokenAtMs === undefined) return undefined;
  return (firstTokenAtMs - startedAtMs) / 1000;
}

function calcElapsed(model: CouncilModel): number | undefined {
  const { startedAtMs, completedAtMs } = model.metrics;
  if (startedAtMs === undefined) return undefined;
  const end = completedAtMs ?? performance.now();
  return (end - startedAtMs) / 1000;
}

function calcTps(model: CouncilModel): number | undefined {
  const elapsed = calcElapsed(model);
  if (!elapsed || elapsed <= 0) return undefined;
  return model.metrics.tokens / elapsed;
}

type Props = {
  model: CouncilModel;
  message: ChatMessage | undefined;
  onToggleWrong: () => void;
  onToggleCorrect: () => void;
  isElected?: boolean;
};

export function ModelResponseCard({ model, message, onToggleWrong, onToggleCorrect, isElected }: Props) {
  const ttft = calcTtft(model);
  const elapsed = calcElapsed(model);
  const tps = calcTps(model);

  const [collapsed, setCollapsed] = useState(false);

  const verdict = message?.verdict ?? "unmarked";

  return (
    <article
      className={
        "relative flex min-h-[220px] flex-col gap-3 rounded-xl border p-3 " +
        (isElected ? "border-council-blue/60 ring-1 ring-council-blue/30 " : "") +
        model.colorClass
      }
    >
      {verdict === "wrong" && (
        <div className="absolute inset-0 z-10 grid place-items-center rounded-xl bg-council-red/20">
          <div className="rounded-lg border border-council-red bg-black/50 px-4 py-2 text-sm font-bold tracking-widest text-white">
            WRONG
          </div>
        </div>
      )}

      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <StatusDot status={model.status} />
            <div className="text-sm font-semibold">{model.name}</div>
            {isElected ? (
              <span className="ml-1 inline-flex items-center rounded-full border border-council-blue/40 bg-council-blue/10 px-2 py-0.5 text-[11px] font-semibold text-council-blue">
                ELECTED
              </span>
            ) : null}
          </div>
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-council-muted">
            <span>Response: {fmtMs(elapsed)}</span>
            <span>TTFT: {ttft === undefined ? "—" : `${ttft.toFixed(2)}s`}</span>
            <span>Tokens: {model.metrics.tokens}</span>
            <span>Tokens/s: {tps === undefined ? "—" : tps.toFixed(2)}</span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            className="rounded-md border border-council-border px-2 py-1 text-xs text-council-muted hover:text-council-text"
            aria-label="Model settings"
            title="Settings"
            onClick={() => {
              // Placeholder: modal not implemented yet.
            }}
          >
            ⚙
          </button>
          <button
            className="rounded-md border border-council-border px-2 py-1 text-xs text-council-muted hover:text-council-text"
            aria-label={collapsed ? "Expand panel" : "Collapse panel"}
            title={collapsed ? "Expand" : "Collapse"}
            onClick={() => setCollapsed((v) => !v)}
          >
            {collapsed ? "+" : "–"}
          </button>
        </div>
      </div>

      {!collapsed && (
        <div className="flex-1 whitespace-pre-wrap rounded-lg border border-council-border bg-black/25 p-3 font-mono text-[12px] leading-relaxed">
          {message?.text?.trim().length ? (
            message.text
          ) : (
            <span className="text-council-muted">
              {model.status === "processing" ? "Generating…" : "No response yet."}
            </span>
          )}
        </div>
      )}

      <div className="flex items-center justify-end gap-2">
        <button
          onClick={onToggleCorrect}
          className={
            "rounded-md border px-3 py-1 text-xs font-semibold " +
            (verdict === "correct"
              ? "border-council-green bg-council-green/20 text-white"
              : "border-council-border text-council-muted hover:text-council-text")
          }
        >
          Correct
        </button>
        <button
          onClick={onToggleWrong}
          className={
            "rounded-md border px-3 py-1 text-xs font-semibold " +
            (verdict === "wrong"
              ? "border-council-red bg-council-red/20 text-white"
              : "border-council-border text-council-muted hover:text-council-text")
          }
        >
          Wrong
        </button>
      </div>
    </article>
  );
}
