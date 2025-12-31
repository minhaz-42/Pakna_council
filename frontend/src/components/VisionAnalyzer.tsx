import React, { useState, useRef } from "react";
import { useCouncilStore } from "../store/councilStore";

interface VisionAnalysisState {
  jobId: string | null;
  status: "idle" | "extracting" | "analyzing" | "generating" | "complete" | "failed";
  processingMode: "celery" | "in-process" | null;
  progress: {
    stage: string;
    current: number;
    total: number;
  } | null;
  analysis: any | null;
  outputVideoUrl: string | null;
  error: string | null;
}

export function VisionAnalyzer() {
  const createStarredVisionSession = useCouncilStore((s) => s.createStarredVisionSession);

  const [state, setState] = useState<VisionAnalysisState>({
    jobId: null,
    status: "idle",
    processingMode: null,
    progress: null,
    analysis: null,
    outputVideoUrl: null,
    error: null,
  });

  const [videoSource, setVideoSource] = useState<"upload" | "webcam" | "multicam">("upload");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [cameraIndices, setCameraIndices] = useState<string>("0");
  const [settings, setSettings] = useState({
    targetFps: 15,
    maxDuration: 10,
    enableYolo: true,
    enableCouncil: false,
    enableEmotion: false,
    annotateOutput: true,
    interpolateFrames: false,
  });

  const fileInputRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      if (!file.type.startsWith("video/")) {
        setSelectedFile(null);
        setState((s) => ({
          ...s,
          error: "Please select a valid video file",
        }));
        return;
      }
      setSelectedFile(file);
    }
  };

  const startWebcamCapture = async () => {
    if (!videoRef.current) return;

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480 },
      });
      videoRef.current.srcObject = stream;
      setVideoSource("webcam");
    } catch (error) {
      console.error("Webcam error:", error);
      setState((s) => ({ ...s, error: "Failed to access webcam" }));
    }
  };

  const captureFromWebcam = async () => {
    if (!videoRef.current || !canvasRef.current) return;

    // IMPORTANT: The vision pipeline expects a *video* for upload mode.
    // Capturing a single PNG frame and sending it as `video_file` causes
    // backend frame extraction to fail with "No frames extracted".
    // For webcam mode we rely on server-side capture (OpenCV) via video_source=webcam.
    setSelectedFile(null);

    const stream = videoRef.current.srcObject as MediaStream;
    stream?.getTracks().forEach((track) => track.stop());
    videoRef.current.srcObject = null;
    setVideoSource("webcam");
  };

  const startAnalysis = async () => {
    if (videoSource === "upload" && !selectedFile) {
      setState((s) => ({ ...s, error: "Please select a video file" }));
      return;
    }

    setState((s) => ({
      ...s,
      status: "extracting",
      processingMode: null,
      error: null,
      analysis: null,
      outputVideoUrl: null,
    }));

    try {
      // Submit job
      const formData = new FormData();
      if (selectedFile) {
        formData.append("video_file", selectedFile);
      }
      formData.append("video_source", videoSource);
      if (videoSource === "multicam") {
        formData.append("camera_indices", cameraIndices);
      }
      formData.append("target_fps", String(settings.targetFps));
      formData.append("max_duration", String(settings.maxDuration));
      formData.append("enable_yolo", String(settings.enableYolo));
      formData.append("enable_council", String(settings.enableCouncil));
      formData.append("enable_emotion", String(settings.enableEmotion));
      formData.append("annotate_output", String(settings.annotateOutput));
      formData.append("interpolate_frames", String(settings.interpolateFrames));

      const startResponse = await fetch("/api/vision/analyze/start/", {
        method: "POST",
        body: formData,
      });

      if (!startResponse.ok) {
        const errorData = await startResponse.json();
        throw new Error(errorData.error || "Failed to start analysis");
      }

      const { job_id, use_celery } = await startResponse.json();
      setState((s) => ({
        ...s,
        jobId: job_id,
        processingMode: use_celery ? "celery" : "in-process",
      }));

      // Stream progress
      const eventSource = new EventSource(
        `/api/vision/analyze/status/?job_id=${job_id}`
      );

      eventSource.addEventListener("extracting", (e) => {
        const payload = JSON.parse(e.data);
        setState((s) => ({
          ...s,
          status: "extracting",
          progress: { stage: "extracting", current: 0, total: 100 },
        }));
      });

      eventSource.addEventListener("extracted", (e) => {
        const payload = JSON.parse(e.data);
        setState((s) => ({
          ...s,
          progress: {
            stage: "extracted",
            current: payload.frame_count || 0,
            total: payload.frame_count || 100,
          },
        }));
      });

      eventSource.addEventListener("analyzing", (e) => {
        setState((s) => ({
          ...s,
          status: "analyzing",
          progress: { stage: "analyzing", current: 0, total: 100 },
        }));
      });

      eventSource.addEventListener("progress", (e) => {
        const payload = JSON.parse(String((e as MessageEvent).data ?? "{}"));
        setState((s) => ({
          ...s,
          progress: {
            stage: payload.stage || "processing",
            current: payload.current || 0,
            total: payload.total || 100,
          },
        }));
      });

      eventSource.addEventListener("analyzed", (e) => {
        const payload = JSON.parse(String((e as MessageEvent).data ?? "{}"));
        setState((s) => ({
          ...s,
          status: "generating",
          progress: { stage: "generating", current: 0, total: 100 },
        }));
      });

      eventSource.addEventListener("generating", (e) => {
        setState((s) => ({
          ...s,
          status: "generating",
          progress: { stage: "generating", current: 0, total: 100 },
        }));
      });

      eventSource.addEventListener("complete", (e) => {
        const payload = JSON.parse(String((e as MessageEvent).data ?? "{}"));
        setState((s) => ({
          ...s,
          status: "complete",
          analysis: payload.analysis,
          outputVideoUrl: payload.output_video_url,
          progress: null,
        }));
        eventSource.close();
      });

      eventSource.addEventListener("error", (e) => {
        let payload: any = {};
        try { payload = JSON.parse(String((e as MessageEvent).data ?? "{}")); } catch {}
        setState((s) => ({
          ...s,
          status: "failed",
          error: payload.error || "Analysis failed",
          progress: null,
        }));
        eventSource.close();
      });
    } catch (error) {
      setState((s) => ({
        ...s,
        status: "failed",
        error: String(error),
      }));
    }
  };

  const progressPercent =
    state.progress && state.progress.total > 0
      ? Math.round((state.progress.current / state.progress.total) * 100)
      : 0;

  const statusLabel: Record<VisionAnalysisState["status"], string> = {
    idle: "Idle",
    extracting: "Extracting",
    analyzing: "Analyzing",
    generating: "Generating",
    complete: "Complete",
    failed: "Failed",
  };

  const StatusBadge = ({ status }: { status: VisionAnalysisState["status"] }) => {
    const cls =
      status === "complete"
        ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
        : status === "failed"
          ? "border-red-500/30 bg-red-500/10 text-red-300"
          : status === "idle"
            ? "border-council-border bg-council-panel/30 text-council-muted"
            : "border-council-blue/30 bg-council-blue/10 text-council-blue";
    return (
      <span className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-semibold ${cls}`}>
        {statusLabel[status].toUpperCase()}
      </span>
    );
  };

  return (
    <div className="flex flex-col gap-6 p-6 max-w-4xl mx-auto">
      <div className="rounded-lg border border-council-border bg-council-panel/50 p-6">
        <div className="flex items-start justify-between gap-3 mb-6">
          <div>
            <h2 className="text-lg font-semibold">Vision Analysis Pipeline</h2>
            <p className="text-sm text-council-muted mt-1">
              Analyze videos with object detection, motion detection, and enhanced output video.
            </p>
          </div>
          <StatusBadge status={state.status} />
        </div>

        {/* Source Selection */}
        <fieldset className="mb-6">
          <legend className="block text-sm font-semibold mb-2">Video Source</legend>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <label className={`flex items-center gap-3 rounded-lg border px-3 py-2 cursor-pointer transition-colors ${videoSource === "upload" ? "border-council-blue bg-council-blue/10" : "border-council-border bg-council-panel/30 hover:border-council-blue/60"}`}>
              <input
                type="radio"
                checked={videoSource === "upload"}
                onChange={() => setVideoSource("upload")}
                className="w-4 h-4"
              />
              <div className="min-w-0">
                <div className="text-sm font-medium">Upload Video</div>
                <div className="text-xs text-council-muted">Analyze a local file</div>
              </div>
            </label>
            <label className={`flex items-center gap-3 rounded-lg border px-3 py-2 cursor-pointer transition-colors ${videoSource === "webcam" ? "border-council-blue bg-council-blue/10" : "border-council-border bg-council-panel/30 hover:border-council-blue/60"}`}>
              <input
                type="radio"
                checked={videoSource === "webcam"}
                onChange={() => setVideoSource("webcam")}
                className="w-4 h-4"
              />
              <div className="min-w-0">
                <div className="text-sm font-medium">Webcam Capture</div>
                <div className="text-xs text-council-muted">Server-side capture</div>
              </div>
            </label>
            <label className={`flex items-center gap-3 rounded-lg border px-3 py-2 cursor-pointer transition-colors ${videoSource === "multicam" ? "border-council-blue bg-council-blue/10" : "border-council-border bg-council-panel/30 hover:border-council-blue/60"}`}>
              <input
                type="radio"
                checked={videoSource === "multicam"}
                onChange={() => setVideoSource("multicam")}
                className="w-4 h-4"
              />
              <div className="min-w-0">
                <div className="text-sm font-medium">Multi-camera (laptop)</div>
                <div className="text-xs text-council-muted">Tile multiple streams</div>
              </div>
            </label>
          </div>
        </fieldset>
        {/* Upload Section */}
        {videoSource === "upload" && (
          <div className="mb-6">
            <div
              className="border-2 border-dashed border-council-border rounded-lg p-8 text-center cursor-pointer hover:border-council-blue transition-colors"
              onClick={() => fileInputRef.current?.click()}>
              <input
                ref={fileInputRef}
                type="file"
                accept="video/*"
                onChange={handleFileChange}
                hidden
              />
              <div className="flex flex-col items-center">
                <svg className="w-12 h-12 text-council-muted mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                </svg>
                <p className="text-sm font-medium">
                  {selectedFile ? selectedFile.name : "Click to select video file"}
                </p>
                <p className="text-xs text-council-muted mt-1">
                  Tip: keep it short (5–10s) for faster runs
                </p>
              </div>
            </div>
          </div>
        )}

        {/* Webcam Section */}
        {videoSource === "webcam" && (
          <div className="mb-6 space-y-4">
            <video
              ref={videoRef}
              autoPlay
              playsInline
              className="w-full rounded-lg bg-black mb-4"
            />
            {videoRef.current?.srcObject ? (
              <button
                onClick={captureFromWebcam}
                className="w-full px-4 py-2 bg-blue-600 text-white rounded-lg font-medium hover:bg-blue-700"
              >
                Stop Preview
              </button>
            ) : (
              <button
                onClick={startWebcamCapture}
                className="w-full px-4 py-2 bg-blue-600 text-white rounded-lg font-medium hover:bg-blue-700"
              >
                Start Webcam
              </button>
            )}
            <canvas ref={canvasRef} hidden />
          </div>
        )}

        {videoSource === "multicam" && (
          <div className="mb-6">
            <label className="flex flex-col gap-2">
              <span className="text-sm font-medium">Camera Indices</span>
              <input
                type="text"
                value={cameraIndices}
                onChange={(e) => setCameraIndices(e.target.value)}
                placeholder="0,1"
                className="px-3 py-2 border border-council-border rounded-lg bg-council-panel text-council-text focus:outline-none focus:ring-2 focus:ring-council-blue/30"
              />
              <span className="text-xs text-council-muted">
                Comma-separated (example: 0,1). Your laptop likely only has 0.
              </span>
            </label>
          </div>
        )}

        {/* Settings */}
        <div className="mb-6 grid grid-cols-1 gap-4">
          <div className="rounded-lg border border-council-border bg-council-panel/30 p-4">
            <div className="flex items-baseline justify-between gap-3 mb-3">
              <h3 className="text-sm font-semibold">Capture Settings</h3>
              <span className="text-xs text-council-muted">Applies to upload/webcam/multicam</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <label className="flex flex-col gap-2">
                <span className="text-sm font-medium">Target FPS</span>
                <input
                  type="number"
                  value={settings.targetFps}
                  onChange={(e) =>
                    setSettings((s) => ({
                      ...s,
                      targetFps: parseInt(e.target.value) || 15,
                    }))
                  }
                  min="5"
                  max="30"
                  className="px-3 py-2 border border-council-border rounded-lg bg-council-panel text-council-text focus:outline-none focus:ring-2 focus:ring-council-blue/30"
                />
              </label>

              <label className="flex flex-col gap-2">
                <span className="text-sm font-medium">Max Duration (s)</span>
                <input
                  type="number"
                  value={settings.maxDuration}
                  onChange={(e) =>
                    setSettings((s) => ({
                      ...s,
                      maxDuration: parseInt(e.target.value) || 10,
                    }))
                  }
                  min="1"
                  max="30"
                  className="px-3 py-2 border border-council-border rounded-lg bg-council-panel text-council-text focus:outline-none focus:ring-2 focus:ring-council-blue/30"
                />
              </label>
            </div>
          </div>

          <div className="rounded-lg border border-council-border bg-council-panel/30 p-4">
            <h3 className="text-sm font-semibold mb-3">Processing</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="flex items-start gap-3 rounded-lg border border-council-border bg-council-panel/30 p-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.enableYolo}
                  onChange={(e) =>
                    setSettings((s) => ({
                      ...s,
                      enableYolo: e.target.checked,
                      enableCouncil: e.target.checked ? s.enableCouncil : false,
                    }))
                  }
                  className="w-4 h-4 mt-0.5"
                />
                <div className="min-w-0">
                  <div className="text-sm font-medium">Enable YOLO Detection</div>
                  <div className="text-xs text-council-muted">Detect objects per frame</div>
                </div>
              </label>

              <label
                className={`flex items-start gap-3 rounded-lg border border-council-border bg-council-panel/30 p-3 cursor-pointer ${!settings.enableYolo ? "opacity-60 cursor-not-allowed" : ""}`}
                title={!settings.enableYolo ? "Enable YOLO first" : ""}
              >
                <input
                  type="checkbox"
                  checked={settings.enableCouncil}
                  onChange={(e) =>
                    setSettings((s) => ({
                      ...s,
                      enableCouncil: e.target.checked,
                    }))
                  }
                  className="w-4 h-4 mt-0.5"
                  disabled={!settings.enableYolo}
                />
                <div className="min-w-0">
                  <div className="text-sm font-medium">Enable Council Mode</div>
                  <div className="text-xs text-council-muted">Multi-model fusion (slower)</div>
                </div>
              </label>

              <label className="flex items-start gap-3 rounded-lg border border-council-border bg-council-panel/30 p-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.enableEmotion}
                  onChange={(e) =>
                    setSettings((s) => ({
                      ...s,
                      enableEmotion: e.target.checked,
                    }))
                  }
                  className="w-4 h-4 mt-0.5"
                />
                <div className="min-w-0">
                  <div className="text-sm font-medium">Enable Face Emotion Detection</div>
                  <div className="text-xs text-council-muted">DeepFace (slower, downloads weights)</div>
                </div>
              </label>

              <label className="flex items-start gap-3 rounded-lg border border-council-border bg-council-panel/30 p-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.annotateOutput}
                  onChange={(e) =>
                    setSettings((s) => ({
                      ...s,
                      annotateOutput: e.target.checked,
                    }))
                  }
                  className="w-4 h-4 mt-0.5"
                />
                <div className="min-w-0">
                  <div className="text-sm font-medium">Annotate Output</div>
                  <div className="text-xs text-council-muted">Draw boxes and labels</div>
                </div>
              </label>

              <label className="flex items-start gap-3 rounded-lg border border-council-border bg-council-panel/30 p-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.interpolateFrames}
                  onChange={(e) =>
                    setSettings((s) => ({
                      ...s,
                      interpolateFrames: e.target.checked,
                    }))
                  }
                  className="w-4 h-4 mt-0.5"
                />
                <div className="min-w-0">
                  <div className="text-sm font-medium">Interpolate Frames</div>
                  <div className="text-xs text-council-muted">Smoother output (slower)</div>
                </div>
              </label>
            </div>
          </div>
        </div>

        {/* Start Button */}
        <button
          onClick={startAnalysis}
          disabled={state.status !== "idle"}
          className="w-full px-4 py-3 bg-council-blue text-white rounded-lg font-semibold hover:bg-council-blue/90 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {state.status === "idle" ? "Start Analysis" : `Running (${statusLabel[state.status]})`}
        </button>
      </div>

      {/* Progress */}
      {state.status !== "idle" && state.status !== "complete" && state.status !== "failed" && (
        <div className="rounded-lg border border-council-border bg-council-panel/50 p-6">
          <div className="mb-3 flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <StatusBadge status={state.status} />
              <span className="text-sm font-medium truncate">
                {state.progress?.stage || statusLabel[state.status]}
              </span>
            </div>
            <span className="text-sm font-semibold tabular-nums">{progressPercent}%</span>
          </div>
          {state.processingMode && (
            <p className="text-xs text-council-muted mb-2">
              Backend: {state.processingMode === "celery" ? "Celery worker" : "In-process"}
            </p>
          )}
          <div className="w-full bg-council-border rounded-full h-2">
            <div
              className="bg-council-blue h-2 rounded-full transition-all duration-300"
              style={{ width: `${progressPercent}%` }}
            />
          </div>
          {state.progress && (
            <p className="text-xs text-council-muted mt-2">
              {state.progress.current} / {state.progress.total}
            </p>
          )}
        </div>
      )}

      {/* Results */}
      {state.status === "complete" && state.analysis && (
        <div className="rounded-lg border border-council-border bg-council-panel/50 p-6 space-y-4">
          <div className="flex items-baseline justify-between gap-4">
            <div className="flex items-center gap-3">
              <h3 className="text-lg font-semibold">Analysis Results</h3>
              <StatusBadge status={state.status} />
            </div>
            <div className="flex items-center gap-3">
              {state.processingMode ? (
                <span className="text-xs text-council-muted">
                  Backend: {state.processingMode === "celery" ? "Celery worker" : "In-process"}
                </span>
              ) : null}
              <button
                type="button"
                className="rounded-md border border-council-border bg-black/10 px-3 py-2 text-xs font-semibold text-council-text hover:bg-white/5"
                onClick={() => {
                  const objects = Array.isArray(state.analysis?.objects) ? state.analysis.objects : [];
                  const objectsLine = objects.length ? `Detected objects: ${objects.join(", ")}` : "Detected objects: none";
                  const msg =
                    `Vision Pipeline result\n` +
                    `- Duration: ${state.analysis?.duration}\n` +
                    `- Scene: ${state.analysis?.dominant_scene}\n` +
                    `- Motion: ${state.analysis?.motion ? "Yes" : "No"}\n` +
                    `- Frames: ${state.analysis?.frame_count}\n` +
                    `- ${objectsLine}\n\n` +
                    `${state.analysis?.activity_summary ? `Summary: ${state.analysis.activity_summary}\n\n` : ""}` +
                    `${state.outputVideoUrl ? `Output video: ${state.outputVideoUrl}\n\n` : ""}` +
                    `Please summarize what happened and list any notable events.`;

                  const title = `Vision Pipeline — ${new Date().toLocaleString([], { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" })}`;
                  createStarredVisionSession({ title, initialMessage: msg });
                }}
              >
                Star as new Vision chat
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="rounded-lg border border-council-border bg-council-panel/30 p-4">
              <p className="text-xs text-council-muted">Duration</p>
              <p className="text-lg font-semibold tabular-nums">{state.analysis.duration}</p>
            </div>
            <div className="rounded-lg border border-council-border bg-council-panel/30 p-4">
              <p className="text-xs text-council-muted">Scene</p>
              <p className="text-lg font-semibold">{state.analysis.dominant_scene}</p>
            </div>
            <div className="rounded-lg border border-council-border bg-council-panel/30 p-4">
              <p className="text-xs text-council-muted">Motion</p>
              <p className="text-lg font-semibold">{state.analysis.motion ? "Yes" : "No"}</p>
            </div>
            <div className="rounded-lg border border-council-border bg-council-panel/30 p-4">
              <p className="text-xs text-council-muted">Frames</p>
              <p className="text-lg font-semibold tabular-nums">{state.analysis.frame_count}</p>
            </div>
          </div>

          {(() => {
            const detector = state.analysis?.meta?.detector;
            const votes = detector?.votes?.per_model;
            if (!detector || detector.mode !== "council" || !votes) return null;

            const entries = Object.entries(votes)
              .map(([k, v]) => [String(k), Number(v) || 0] as const)
              .sort((a, b) => b[1] - a[1]);
            const winner = detector?.votes?.winner ? String(detector.votes.winner) : null;

            return (
              <div>
                <div className="flex items-center justify-between gap-3 mb-2">
                  <p className="text-sm text-council-muted">Council Summary</p>
                  {winner ? (
                    <span className="px-2 py-1 rounded-full border border-council-blue bg-council-blue/10 text-council-blue text-xs font-semibold">
                      Winner: {winner}
                    </span>
                  ) : null}
                </div>

                <div className="rounded-lg border border-council-border bg-council-panel/30 p-4">
                  <div className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-council-muted">
                    <div>
                      <span>Fusion:</span> <span className="text-council-text font-semibold">{String(detector.fusion || "n/a")}</span>
                    </div>
                    <div>
                      <span>IoU:</span> <span className="text-council-text font-semibold">{String(detector.iou_threshold ?? "n/a")}</span>
                    </div>
                    {typeof detector?.votes?.total_fused_detections === "number" ? (
                      <div>
                        <span>Fused detections:</span>{" "}
                        <span className="text-council-text font-semibold">{String(detector.votes.total_fused_detections)}</span>
                      </div>
                    ) : null}
                  </div>

                  <div className="mt-3 space-y-2">
                    {entries.map(([modelName, count]) => {
                      const isWinner = winner && modelName === winner;
                      return (
                        <div
                          key={modelName}
                          className={
                            "flex items-center justify-between gap-3 rounded-md border px-3 py-2 " +
                            (isWinner
                              ? "border-council-blue bg-council-blue/10"
                              : "border-council-border bg-council-panel/30")
                          }
                        >
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-council-text truncate">{modelName}</p>
                            {isWinner ? (
                              <p className="text-xs text-council-blue font-semibold">Highest vote</p>
                            ) : (
                              <p className="text-xs text-council-muted">&nbsp;</p>
                            )}
                          </div>
                          <div className="text-right">
                            <p className="text-sm font-semibold tabular-nums text-council-text">{count}</p>
                            <p className="text-xs text-council-muted">votes</p>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            );
          })()}

          {state.analysis.objects && state.analysis.objects.length > 0 && (
            <div>
              <p className="text-sm text-council-muted mb-2">Detected Objects</p>
              <div className="flex flex-wrap gap-2">
                {state.analysis.objects.map((obj: string) => (
                  <span
                    key={obj}
                    className="px-3 py-1 bg-council-blue/20 text-council-blue text-sm rounded-full"
                  >
                    {obj}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div>
            <p className="text-sm text-council-muted mb-2">Activity Summary</p>
            <p className="text-lg font-medium">{state.analysis.activity_summary}</p>
          </div>

          {state.analysis?.meta?.emotion ? (
            <div>
              <p className="text-sm text-council-muted mb-2">Face Emotions</p>
              <div className="rounded-lg border border-council-border bg-council-panel/30 p-4">
                <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
                  <div>
                    <span className="text-council-muted">Dominant:</span>{" "}
                    <span className="font-semibold">
                      {state.analysis.meta.emotion.dominant || "—"}
                    </span>
                  </div>
                  <div>
                    <span className="text-council-muted">Faces total:</span>{" "}
                    <span className="font-semibold">{state.analysis.meta.emotion.faces_total ?? 0}</span>
                  </div>
                </div>

                {state.analysis.meta.emotion.distribution ? (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {Object.entries(state.analysis.meta.emotion.distribution)
                      .sort((a: any, b: any) => (Number(b[1]) || 0) - (Number(a[1]) || 0))
                      .slice(0, 6)
                      .map(([k, v]: any) => (
                        <span
                          key={String(k)}
                          className="px-3 py-1 bg-council-blue/10 text-council-text text-xs rounded-full border border-council-border"
                        >
                          {String(k)}: {String(v)}
                        </span>
                      ))}
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}

          {state.outputVideoUrl && (
            <div>
              <p className="text-sm text-council-muted mb-2">Generated Video</p>
              <video
                controls
                className="w-full rounded-lg bg-black max-h-96 border border-council-border"
              >
                <source src={state.outputVideoUrl} type="video/mp4" />
                Your browser does not support video playback
              </video>
            </div>
          )}
        </div>
      )}

      {/* Error */}
      {state.error && (
        <div className="rounded-lg border border-red-500/50 bg-red-500/10 p-4">
          <p className="text-sm text-red-300">{state.error}</p>
        </div>
      )}
    </div>
  );
}
