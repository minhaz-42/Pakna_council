import { useMemo } from "react";
import { useCouncilStore } from "../store/councilStore";
import { ModelResponseCard } from "./ModelResponseCard";
import { ImageMessage } from "./ImageMessage";
import { VerificationBadge } from "./VerificationBadge";
import { VisionMode } from "./VisionMode";

export function ChatPanel() {
  const { activeSessionId, messages, models, markVerdict, councilType } = useCouncilStore();

  const sessionMessages = useMemo(
    () =>
      messages.filter(
        (m) =>
          m.sessionId === activeSessionId &&
          (m.councilType ?? "general") === councilType
      ),
    [messages, activeSessionId, councilType]
  );

  const rounds = useMemo(() => {
    const result: Array<{
      user: typeof sessionMessages[number];
      modelById: Map<string, typeof sessionMessages[number]>;
    }> = [];

    let current:
      | {
          user: typeof sessionMessages[number];
          modelById: Map<string, typeof sessionMessages[number]>;
        }
      | undefined;

    for (const msg of sessionMessages) {
      if (msg.role === "user") {
        current = { user: msg, modelById: new Map() };
        result.push(current);
        continue;
      }

      if (msg.role === "model" && msg.modelId && current) {
        // Keep the latest message per model for this prompt round.
        current.modelById.set(msg.modelId, msg);
      }
    }

    return result;
  }, [sessionMessages]);

  return (
    <section className="flex min-h-0 flex-1 flex-col">
      <header className="flex items-center justify-between border-b border-council-border px-5 py-4">
        <div className="flex items-center gap-4">
          {/* Back button to return to the landing page */}
          <button
            aria-label="Back to landing"
            className="text-sm rounded px-2 py-1 text-council-muted hover:text-white focus:outline-none focus:ring-2 focus:ring-council-blue"
            onClick={() => {
              // Lazily import store setter to avoid adding extra re-renders here.
              useCouncilStore.getState().setView("landing");
            }}
          >
            ← Back
          </button>

          <div>
            <div className="text-lg font-semibold">Pakna Council</div>
            <div className="text-sm text-council-muted">
              {models.filter((m) => m.status === "processing").length
                ? "Generating…"
                : "Ready"}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <VerificationBadge />
          <VisionMode />
          <span className="rounded-full border border-council-border px-3 py-1 text-xs text-council-muted">
            {models.filter((m) => m.status === "processing").length ? "GENERATING" : "IDLE"}
          </span>
        </div>
      </header>

      <div className="flex-1 overflow-auto px-5 py-4">
        <div className="mx-auto flex max-w-[1200px] flex-col gap-4">
          {rounds.length === 0 ? (
            <div className="rounded-xl border border-council-border bg-black/20 p-6 text-sm text-council-muted">
              Send a message to start the council.
            </div>
          ) : (
            rounds.map((round) => (
              <div key={round.user.id} className="flex flex-col gap-4">
                <div className="flex justify-end">
                  <div className="max-w-[780px] rounded-xl border border-council-border bg-black/30 px-4 py-3">
                    <div className="mb-1 text-right text-xs font-semibold uppercase tracking-widest text-council-muted">
                      You
                    </div>
                    <div className="whitespace-pre-wrap text-sm leading-relaxed">
                      {round.user.text}
                    </div>
                    {round.user.imageDataUrl && round.user.text.startsWith("Camera motion event.") ? (
                      <div className="mt-3">
                        <ImageMessage
                          dataUrl={round.user.imageDataUrl}
                          title="Camera Snapshot"
                          filename={`pakna-camera-${round.user.id}.png`}
                        />
                      </div>
                    ) : null}
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                  {models.map((m) => {
                    const msg = round.modelById.get(m.id);
                    return (
                      <ModelResponseCard
                        key={`${round.user.id}-${m.id}`}
                        model={m}
                        message={msg}
                        onToggleCorrect={() =>
                          msg &&
                          markVerdict(
                            msg.id,
                            msg.verdict === "correct" ? "unmarked" : "correct"
                          )
                        }
                        onToggleWrong={() =>
                          msg &&
                          markVerdict(
                            msg.id,
                            msg.verdict === "wrong" ? "unmarked" : "wrong"
                          )
                        }
                      />
                    );
                  })}
                </div>

                {(() => {
                  const finals = [
                    round.modelById.get("council_final"),
                    round.modelById.get("math_council_final"),
                  ].filter((m) => Boolean(m?.text?.trim()));
                  if (finals.length === 0) return null;
                  return finals.map((finalMsg) => (
                    <div key={finalMsg!.id} className="rounded-xl border border-council-border bg-black/20 p-4">
                      <div className="mb-2 text-xs font-semibold uppercase tracking-widest text-council-muted">
                        Final Answer
                      </div>
                      <div className="whitespace-pre-wrap text-sm leading-relaxed">
                        {finalMsg!.text}
                      </div>
                    </div>
                  ));
                })()}

                {(() => {
                  const img = round.modelById.get("image_gen");
                  if (!img) return null;
                  if (img.imageDataUrl)
                    return <ImageMessage dataUrl={img.imageDataUrl} title="Generated Image" />;
                  if (!img.text?.trim()) return null;
                  return (
                    <div className="rounded-xl border border-council-border bg-black/20 p-4">
                      <div className="mb-2 text-xs font-semibold uppercase tracking-widest text-council-muted">
                        Image Generation
                      </div>
                      <div className="whitespace-pre-wrap text-sm leading-relaxed">{img.text}</div>
                    </div>
                  );
                })()}
              </div>
            ))
          )}
        </div>
      </div>
    </section>
  );
}
