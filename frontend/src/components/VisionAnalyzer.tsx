import React, { useState, useRef } from "react";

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
  const [state, setState] = useState<VisionAnalysisState>({
    jobId: null,
    status: "idle",
    processingMode: null,
    progress: null,
    analysis: null,
    outputVideoUrl: null,
    error: null,
  });

  const [videoSource, setVideoSource] = useState<"upload" | "webcam">("upload");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [settings, setSettings] = useState({
    targetFps: 15,
    maxDuration: 10,
    enableYolo: true,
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
      formData.append("target_fps", String(settings.targetFps));
      formData.append("max_duration", String(settings.maxDuration));
      formData.append("enable_yolo", String(settings.enableYolo));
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

  return (
    <div className="flex flex-col gap-6 p-6 max-w-4xl mx-auto">
      <div className="rounded-lg border border-council-border bg-council-panel/50 p-6">
        <h2 className="text-lg font-semibold mb-4">Vision Analysis Pipeline</h2>

        {/* Source Selection */}
        <div className="mb-6">
          <label className="block text-sm font-medium mb-2">Video Source</label>
          <div className="flex gap-4">
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="radio"
                checked={videoSource === "upload"}
                onChange={() => setVideoSource("upload")}
                className="w-4 h-4"
              />
              <span>Upload Video</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="radio"
                checked={videoSource === "webcam"}
                onChange={() => setVideoSource("webcam")}
                className="w-4 h-4"
              />
              <span>Webcam Capture</span>
            </label>
          </div>
        </div>
            {state.analysis?.activity_summary ? (
              <p className="text-lg font-medium leading-relaxed">
                {state.analysis.activity_summary}
              </p>
            ) : null}
        {/* Upload Section */}
        {videoSource === "upload" && (
          <div className="mb-6">
            <div className="border-2 border-dashed border-council-border rounded-lg p-8 text-center cursor-pointer hover:border-council-blue"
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
                  Supports 5-10 second videos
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

        {/* Settings */}
        <div className="grid grid-cols-2 gap-4 mb-6">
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
              className="px-3 py-2 border border-council-border rounded-lg bg-council-panel text-council-text"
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
              className="px-3 py-2 border border-council-border rounded-lg bg-council-panel text-council-text"
            />
          </label>

          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={settings.enableYolo}
              onChange={(e) =>
                setSettings((s) => ({
                  ...s,
                  enableYolo: e.target.checked,
                }))
              }
              className="w-4 h-4"
            />
            <span className="text-sm font-medium">Enable YOLO Detection</span>
          </label>

          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={settings.annotateOutput}
              onChange={(e) =>
                setSettings((s) => ({
                  ...s,
                  annotateOutput: e.target.checked,
                }))
              }
              className="w-4 h-4"
            />
            <span className="text-sm font-medium">Annotate Output</span>
          </label>

          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={settings.interpolateFrames}
              onChange={(e) =>
                setSettings((s) => ({
                  ...s,
                  interpolateFrames: e.target.checked,
                }))
              }
              className="w-4 h-4"
            />
            <span className="text-sm font-medium">Interpolate Frames</span>
          </label>
        </div>

        {/* Start Button */}
        <button
          onClick={startAnalysis}
          disabled={state.status !== "idle"}
          className="w-full px-4 py-3 bg-council-blue text-white rounded-lg font-semibold hover:bg-council-blue/90 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {state.status === "idle" ? "Start Analysis" : state.status.toUpperCase()}
        </button>
      </div>

      {/* Progress */}
      {state.status !== "idle" && state.status !== "complete" && state.status !== "failed" && (
        <div className="rounded-lg border border-council-border bg-council-panel/50 p-6">
          <div className="mb-2 flex justify-between">
            <span className="text-sm font-medium">
              {state.progress?.stage || state.status}
            </span>
            <span className="text-sm font-medium">{progressPercent}%</span>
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
            <h3 className="text-lg font-semibold">Analysis Results</h3>
            {state.processingMode && (
              <span className="text-xs text-council-muted">
                Backend: {state.processingMode === "celery" ? "Celery worker" : "In-process"}
              </span>
            )}
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <p className="text-sm text-council-muted">Duration</p>
              <p className="text-lg font-semibold">{state.analysis.duration}</p>
            </div>
            <div>
              <p className="text-sm text-council-muted">Scene</p>
              <p className="text-lg font-semibold">{state.analysis.dominant_scene}</p>
            </div>
            <div>
              <p className="text-sm text-council-muted">Motion</p>
              <p className="text-lg font-semibold">
                {state.analysis.motion ? "Yes" : "No"}
              </p>
            </div>
            <div>
              <p className="text-sm text-council-muted">Frames</p>
              <p className="text-lg font-semibold">{state.analysis.frame_count}</p>
            </div>
          </div>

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

          {state.outputVideoUrl && (
            <div>
              <p className="text-sm text-council-muted mb-2">Generated Video</p>
              <video
                controls
                className="w-full rounded-lg bg-black max-h-96"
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
