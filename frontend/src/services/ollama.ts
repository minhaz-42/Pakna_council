export type ImageGenerateStartRequest = {
  model: string;
  prompt: string;
  // Optional: when provided, backend will run img2img (A1111) instead of txt2img.
  initImageDataUrl?: string;
  // Preferred: upload image via /api/vision/upload/ and pass the returned image_path.
  initImagePath?: string;
  denoisingStrength?: number;
  preset?: "fast" | "quality" | string;
  negativePrompt?: string;
  seed?: number;
  numImages?: number;
  steps?: number;
  width?: number;
  height?: number;
  cfgScale?: number;
  samplerName?: string;
  timeoutMs?: number;
};

export type ImageGenerateStartResponse = { id: string };

export type ImageStreamProgressEvent = {
  model?: string;
  status?: string;
  pct?: number;
  completed?: number;
  total?: number;
  index?: number;
};

export type ImageStreamImageEvent = {
  model?: string;
  index?: number;
  imageIndex?: number;
  dataUrl: string;
};

export type ImageStreamErrorEvent = {
  model?: string;
  error: string;
  details?: string;
  hint?: string;
};

export async function startImageGeneration(
  req: ImageGenerateStartRequest
): Promise<ImageGenerateStartResponse> {
  import("../store/councilStore").then((mod) => {});
  // dynamic import above ensures no circular dependency at module init
  const authToken = (globalThis as any).__PAKNA_STORE__?.getState?.()?.authToken;
  const headers: Record<string,string> = { "Content-Type": "application/json" };
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  const res = await fetch("/api/image/generate/start/", {
    method: "POST",
    headers,
    body: JSON.stringify(req),
  });

  const payload = await res.json().catch(() => null);
  if (!res.ok || !payload?.id) {
    const msg = payload?.error || payload?.details || `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return payload as ImageGenerateStartResponse;
}

export function openImageGenerationStream(id: string): EventSource {
  return new EventSource(`/api/image/generate/stream/?id=${encodeURIComponent(id)}`);
}

export type VideoGenerateStartRequest = {
  prompt: string;
  backend?: string;
  params?: Record<string, any>;
  timeoutMs?: number;
};

export type VideoGenerateStartResponse = { job_id: string };

export async function startVideoGeneration(
  req: VideoGenerateStartRequest
): Promise<VideoGenerateStartResponse> {
  const authToken = (globalThis as any).__PAKNA_STORE__?.getState?.()?.authToken;
  const headers: Record<string,string> = { "Content-Type": "application/json" };
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  const res = await fetch("/api/video/start/", {
    method: "POST",
    headers,
    body: JSON.stringify(req),
  });

  const payload = await res.json().catch(() => null);
  if (!res.ok || !payload?.job_id) {
    const msg = payload?.error || payload?.details || `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return payload as VideoGenerateStartResponse;
}

export function openVideoGenerationStream(jobId: string): EventSource {
  // Prefer same-origin URLs (works in production and with Vite proxy).
  // If you deploy frontend and backend on different origins, set VITE_API_BASE.
  const backendBase = (import.meta as any).env?.VITE_API_BASE;
  const url = backendBase
    ? `${backendBase}/api/video/stream/?id=${encodeURIComponent(jobId)}`
    : `/api/video/stream/?id=${encodeURIComponent(jobId)}`;
  return new EventSource(url);
}
