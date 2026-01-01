import { useMemo, useCallback, useState } from "react";
import { useCouncilStore } from "../store/councilStore";
import { useImageStore } from "../stores/imageStore";
import { ModelResponseCard } from "./ModelResponseCard";
import { ImageMessage } from "./ImageMessage";
import { VerificationBadge } from "./VerificationBadge";
import { VisionMode } from "./VisionMode";

export function ChatPanel() {
  const { activeSessionId, messages, models, markVerdict, councilType, sessions } = useCouncilStore();
  const { videoProgressText, videoGenerating } = useImageStore();

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) || null,
    [sessions, activeSessionId]
  );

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

  const electedModelIdForRound = useCallback(
    (round: { modelById: Map<string, typeof sessionMessages[number]> }) => {
      const candidates = [
        round.modelById.get("council_final"),
        round.modelById.get("math_council_final"),
      ].filter(Boolean);

      const finalWithBest = candidates.find((m) => m?.bestModelId || m?.bestModelTag) ?? candidates[0];
      if (!finalWithBest) return undefined;

      if (finalWithBest.bestModelId) return finalWithBest.bestModelId;

      const bestTag = (finalWithBest.bestModelTag ?? "").trim();
      if (!bestTag) return undefined;

      const match = models.find((m) => (m.ollamaModel ?? "").trim() === bestTag);
      return match?.id;
    },
    [models]
  );

  // Collect IDs of model messages that are rendered inside rounds so we can
  // also render any standalone `video_gen` messages that don't have a user
  // prompt (video generation flow intentionally omits a `user` message).
  const renderedModelIds = useMemo(() => {
    const ids = new Set<string>();
    for (const round of rounds) {
      for (const m of round.modelById.values()) ids.add(m.id);
    }
    return ids;
  }, [rounds]);

  // video modal removed: video generation now handled via BottomBar mediaMode

  return (
    <section className="flex min-h-0 flex-1 flex-col">
      <header className="flex items-center justify-between border-b border-council-border px-5 py-4">
        <div>
          <div className="text-lg font-semibold">Pakna Council</div>
          {activeSession?.title ? (
            <div className="mt-0.5 text-xs text-council-muted truncate max-w-[60vw]">
              Session: <span className="text-council-text font-semibold">{activeSession.title}</span>
            </div>
          ) : null}
          <div className="text-sm text-council-muted">
            {models.filter((m) => m.status === "processing").length
              ? "Generating…"
              : "Ready"}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <VerificationBadge />
          <VisionMode />
          {/* Video generation integrated into BottomBar (Image/Video Gen toggles) */}
          <span className="rounded-full border border-council-border px-3 py-1 font-mono text-[11px] text-council-muted">
            <span className="text-council-muted">Server:</span> 8900–8010
            <span className="mx-2 text-council-border">•</span>
            <span className="text-council-amber">Check:</span> All models &lt;{new Date().toLocaleTimeString()}&gt;
            <span className="mx-2 text-council-border">•</span>
            <span>{models.filter((m) => m.status === "processing").length ? "Processing" : "Ready"}</span>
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
                    {round.user.imageDataUrl ? (
                      <div className="mt-3">
                        <ImageMessage
                          dataUrl={round.user.imageDataUrl}
                          title={round.user.text.startsWith("Camera motion event.") ? "Camera Snapshot" : "Uploaded Image"}
                          filename={
                            round.user.text.startsWith("Camera motion event.")
                              ? `pakna-camera-${round.user.id}.png`
                              : `pakna-upload-${round.user.id}.png`
                          }
                        />
                      </div>
                    ) : null}
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                  {(() => {
                    const electedId = electedModelIdForRound(round);
                    return models.map((m) => {
                      const msg = round.modelById.get(m.id);
                      return (
                        <ModelResponseCard
                          key={`${round.user.id}-${m.id}`}
                          model={m}
                          message={msg}
                          isElected={Boolean(electedId && m.id === electedId)}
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
                    });
                  })()}
                </div>

                {(() => {
                  const finals = [
                    round.modelById.get("council_final"),
                    round.modelById.get("math_council_final"),
                  ].filter((m) => Boolean(m?.text?.trim()));
                  if (finals.length === 0) return null;
                  return finals.map((finalMsg) => (
                    <div key={finalMsg!.id} className="rounded-xl border border-council-border bg-black/20 p-4">
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                        <div className="text-xs font-semibold uppercase tracking-widest text-council-muted">
                          Final Answer
                        </div>
                        {finalMsg?.bestModelName || finalMsg?.bestModelTag ? (
                          <div className="inline-flex items-center rounded-full border border-council-blue/40 bg-council-blue/10 px-2 py-0.5 text-[11px] font-semibold text-council-blue">
                            Elected: {finalMsg.bestModelName ?? finalMsg.bestModelTag}
                          </div>
                        ) : finalMsg?.synthModelTag ? (
                          <div className="inline-flex items-center rounded-full border border-council-border bg-black/20 px-2 py-0.5 text-[11px] font-semibold text-council-muted">
                            Synth: {finalMsg.synthModelTag}
                          </div>
                        ) : null}
                      </div>
                      <div className="whitespace-pre-wrap text-sm leading-relaxed">
                        {(() => {
                          const electedId =
                            finalMsg?.bestModelId ||
                            (finalMsg?.bestModelTag
                              ? models.find((m) => (m.ollamaModel ?? "").trim() === String(finalMsg.bestModelTag).trim())?.id
                              : undefined);
                          const electedMsg = electedId ? round.modelById.get(electedId) : undefined;
                          const electedText = electedMsg?.text?.trim();
                          return electedText?.length ? electedMsg!.text : finalMsg!.text;
                        })()}
                      </div>
                    </div>
                  ));
                })()}

                {(() => {
                  // Support both image and video generation messages (image_gen / video_gen)
                  const img = round.modelById.get("image_gen") || round.modelById.get("video_gen");
                  if (!img) return null;
                  if (img.imageDataUrl)
                    return <ImageMessage dataUrl={img.imageDataUrl} title="Generated Image" />;
                  if ((img as any).resultUrl)
                    return (
                      <div className="rounded-xl border border-council-border bg-black/20 p-4">
                        <div className="mb-2 text-xs font-semibold uppercase tracking-widest text-council-muted">
                          Generated Video
                        </div>
                        <div>
                          <video src={(img as any).resultUrl} controls width={480} />
                          <div className="mt-2 text-sm text-council-muted">
                            <a href={(img as any).resultUrl} download className="text-blue-500">Download</a>
                          </div>
                        </div>
                      </div>
                    );
                  if (!img.text?.trim()) return null;
                  return (
                    <div className="rounded-xl border border-council-border bg-black/20 p-4">
                      <div className="mb-2 text-xs font-semibold uppercase tracking-widest text-council-muted">
                        {img.modelId === "video_gen" ? "Video Generation" : "Image Generation"}
                      </div>
                      <div className="whitespace-pre-wrap text-sm leading-relaxed">{img.text}</div>
                      {img.modelId === "video_gen" && videoGenerating && videoProgressText ? (
                        <div className="mt-2 text-sm text-council-muted">{videoProgressText}</div>
                      ) : null}
                    </div>
                  );
                })()}
              </div>
            ))
          )}
          {/* Render standalone video messages (no user prompt round) so the
              placeholder and progress are visible immediately when video gen
              is triggered without adding a user message. */}
          {sessionMessages
            .filter((m) => m.role === "model" && m.modelId === "video_gen" && !renderedModelIds.has(m.id))
            .map((img) => {
              const resultUrl = (img as any).resultUrl || (img as any).result_url || (img as any).url;
              return (
                <div key={img.id} className="rounded-xl border border-council-border bg-black/20 p-4">
                  <div className="mb-2 text-xs font-semibold uppercase tracking-widest text-council-muted">
                    Video Generation
                  </div>
                  {img.imageDataUrl ? (
                    <div className="mt-3">
                      <ImageMessage dataUrl={img.imageDataUrl} title="Generated Image" />
                    </div>
                  ) : resultUrl ? (
                    <div>
                      <video src={resultUrl} controls width={640} />
                      <div className="mt-2 text-sm text-council-muted">
                        <a href={resultUrl} download className="text-blue-500">Download</a>
                      </div>
                    </div>
                  ) : (
                    <div className="whitespace-pre-wrap text-sm leading-relaxed">{img.text}</div>
                  )}
                </div>
              );
            })}
        </div>
      </div>

      {/* video modal removed; Video generation uses the same composer (BottomBar) */}
    </section>
  );
}
