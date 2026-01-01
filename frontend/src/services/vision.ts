export type VisionUploadResponse = {
  ok: boolean;
  image_id?: string;
  image_path: string;
  width?: number;
  height?: number;
  format?: string;
  size_kb?: number;
  error?: string;
};

export async function uploadVisionImage(file: File): Promise<VisionUploadResponse> {
  const authToken = (globalThis as any).__PAKNA_STORE__?.getState?.()?.authToken;
  const headers: Record<string, string> = {};
  if (authToken) headers.Authorization = `Bearer ${authToken}`;

  const form = new FormData();
  form.append("image", file);

  const res = await fetch("/api/vision/upload/", {
    method: "POST",
    headers,
    body: form,
  });

  const raw = await res.text().catch(() => "");
  const payload = (() => {
    try {
      return JSON.parse(raw) as VisionUploadResponse;
    } catch {
      return null;
    }
  })();

  if (!res.ok || !payload?.ok || !payload?.image_path) {
    const details = (payload as any)?.details;
    const detailsStr = details ? `\n${JSON.stringify(details)}` : "";
    const msg = (payload as any)?.error || (raw ? raw.slice(0, 300) : `HTTP ${res.status}`);
    throw new Error(`${msg}${detailsStr}`);
  }

  return payload;
}
