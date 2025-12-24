import { useMemo, useState } from "react";
import { useCouncilStore } from "../store/councilStore";
import type { CouncilMode } from "../types";

const modes: Array<{ id: CouncilMode; label: string }> = [
  { id: "research", label: "Research" },
  { id: "council", label: "Council" },
  { id: "custom", label: "Custom" },
];

export function BottomBar() {
  const { mode, setMode, sendUserMessage, regenerateLastPrompt, models, selectedModelId } = useCouncilStore();
  const [text, setText] = useState("");

  const selectedModelName = useMemo(
    () => models.find((m) => m.id === selectedModelId)?.name ?? models[0]?.name ?? "Model",
    [models, selectedModelId]
  );

  const placeholder = useMemo(
    () => (mode === "council" ? "Ask the council…" : "Ask the model…"),
    [mode]
  );

  return (
    <div className="border-t border-council-border bg-council-panel/60 px-5 py-4 backdrop-blur">
      <div className="mx-auto flex max-w-[1200px] flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-council-border bg-black/20 px-3 py-2 font-mono text-[11px] text-council-muted">
          <div>Module on 8900-8010</div>
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-council-amber">Check: {selectedModelName} &lt;{new Date().toLocaleTimeString()}&gt;</span>
            <span>Processing results</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => {
              // Voice input placeholder
            }}
          >
            Voice
          </button>
          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => {
              // Web toggle placeholder
            }}
          >
            Web
          </button>

          <div className="mx-2 h-5 w-px bg-council-border" />

          <div className="flex items-center gap-2">
            {modes.map((m) => {
              const active = mode === m.id;
              return (
                <button
                  key={m.id}
                  onClick={() => setMode(m.id)}
                  className={
                    "rounded-md px-3 py-1 text-xs font-semibold " +
                    (active
                      ? "bg-council-blue text-white"
                      : "border border-council-border text-council-muted hover:text-council-text")
                  }
                >
                  {m.label}
                </button>
              );
            })}
          </div>

          <div className="flex-1" />

          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={regenerateLastPrompt}
          >
            Regenerate
          </button>
          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => {
              // Export placeholder
            }}
          >
            Export
          </button>
          <button
            className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
            onClick={() => {
              // Clear placeholder (not requested to implement behavior yet)
            }}
          >
            Clear
          </button>
        </div>

        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            sendUserMessage(text);
            setText("");
          }}
        >
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={placeholder}
            className="flex-1 rounded-lg border border-council-border bg-black/30 px-4 py-3 text-sm"
          />
          <button
            type="submit"
            className="rounded-lg bg-council-blue px-4 py-3 text-sm font-semibold text-white"
          >
            Send
          </button>
        </form>
      </div>
    </div>
  );
}
