import React, {useState, useRef} from "react";

type ProgressEvent = {
  percent?: number;
  message?: string;
  raw?: string;
  result_url?: string;
};

export default function VideoGenerator() {
  const [prompt, setPrompt] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [progress, setProgress] = useState<number>(0);
  const [resultUrl, setResultUrl] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);

  const start = async () => {
    // Reset state for new job
    setJobId(null);
    setStatus(null);
    setProgress(0);
    setResultUrl(null);
    setErrorMessage(null);
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }

    const res = await fetch("/api/video/start/", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({prompt}),
    });
    if (!res.ok) {
      setStatus("error: failed to start");
      setErrorMessage("failed to start job");
      return;
    }
    const body = await res.json();
    setJobId(body.job_id);
    setStatus("planning");
    const backendBase = (import.meta as any).env?.VITE_API_BASE;
    const streamUrl = backendBase
      ? `${backendBase}/api/video/stream/?id=${encodeURIComponent(body.job_id)}`
      : `/api/video/stream/?id=${encodeURIComponent(body.job_id)}`;
    const es = new EventSource(streamUrl);
    eventSourceRef.current = es;
    es.onmessage = (e) => {
      try {
        const d = JSON.parse(e.data);
        // backend may wrap the published JSON as { raw: "{\\\"event\\\":...}" }
        // or as { event:..., payload:... }
        let msg: any = null;
        if (d.payload !== undefined) {
          msg = typeof d.payload === 'string' ? JSON.parse(d.payload) : d.payload;
        } else if (d.raw !== undefined) {
          try {
            msg = JSON.parse(d.raw);
          } catch (e2) {
            // raw might already be an object-like string
            msg = d.raw;
          }
        } else {
          msg = d;
        }

        const ev = msg?.event || d?.event;
        const payload = msg?.payload || msg;

        if (ev === "error") {
          const errText =
            (typeof payload === "object" && payload && (payload.error || payload.message))
              ? String(payload.error || payload.message)
              : "Video generation failed";
          setErrorMessage(errText);
          setStatus("error");
          es.close();
          return;
        }

        if (ev === "plan" || ev === "prompt") {
          setStatus(ev);
        }
        if (payload && typeof payload === 'object' && payload.percent !== undefined) {
          setProgress(payload.percent ?? 0);
          setStatus("running");
        }
        if (payload && payload.result_url) {
          const url =
            backendBase && typeof payload.result_url === "string" && payload.result_url.startsWith("/media/")
              ? backendBase.replace(/\/+$/u, "") + payload.result_url
              : payload.result_url;
          setResultUrl(url);
          setStatus("complete");
          es.close();
        }
      } catch (err) {
        // best-effort: ignore parse errors
      }
    };
    es.onerror = async () => {
      try {
        // Check backend status before assuming failure
        const statusUrl = backendBase
          ? `${backendBase}/api/video/status/?id=${encodeURIComponent(body.job_id)}`
          : `/api/video/status/?id=${encodeURIComponent(body.job_id)}`;
        const statusRes = await fetch(statusUrl);
        if (statusRes.ok) {
          const statusJson = await statusRes.json();
          if (statusJson.status === 'complete' && statusJson.result_url) {
            const resolved =
              backendBase && typeof statusJson.result_url === 'string' && statusJson.result_url.startsWith('/media/')
                ? backendBase.replace(/\/+$/u, '') + statusJson.result_url
                : statusJson.result_url;
            setResultUrl(resolved);
            setStatus('complete');
            try { es.close(); } catch {}
            return;
          }
          if (statusJson.status === 'failed') {
            setErrorMessage(statusJson.error || 'Video generation failed');
            setStatus('error');
            try { es.close(); } catch {}
            return;
          }
        }
      } catch (e) {
        console.error('[VideoGenerator] onerror status check failed', e);
      }
      setStatus((s) => (s === "complete" ? s : "disconnected"));
    };
  };

  const reset = () => {
    setPrompt("");
    setJobId(null);
    setStatus(null);
    setProgress(0);
    setResultUrl(null);
    setErrorMessage(null);
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
    }
  };

  return (
    <div className="p-4">
      <h3 className="text-lg font-semibold">Generate Short AI Video</h3>
      <textarea 
        className="w-full border p-2" 
        rows={3} 
        value={prompt} 
        onChange={(e)=>setPrompt(e.target.value)} 
        placeholder="Describe the short video..." 
        disabled={status !== null && status !== "complete" && status !== "error"}
      />
      <div className="mt-2 flex gap-2">
        <button 
          className="px-4 py-2 bg-blue-600 text-white disabled:bg-gray-400" 
          onClick={start}
          disabled={!prompt.trim() || (status !== null && status !== "complete" && status !== "error")}
        >
          {status === null ? "Start" : "Start New"}
        </button>
        {(status === "complete" || status?.startsWith("error")) && (
          <button 
            className="px-4 py-2 bg-gray-600 text-white hover:bg-gray-700" 
            onClick={reset}
          >
            Clear
          </button>
        )}
      </div>
      <div className="mt-4">
        <div>Status: {status ?? "idle"}</div>
        <div>Progress: {progress}%</div>
        {status === "error" && errorMessage && (
          <div className="mt-2 text-sm text-red-700">Error: {errorMessage}</div>
        )}
        {resultUrl && (
          <div className="mt-2">
            <video src={resultUrl} controls width={480} />
            <div>
              <a href={resultUrl} download className="text-sm text-blue-600">Download</a>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
