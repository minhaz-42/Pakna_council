// Extend Window interface for __PAKNA_TEST_FAKE_SSE
declare global {
  interface Window {
    __PAKNA_TEST_FAKE_SSE?: boolean;
  }
}
import { useCouncilStore } from "../store/councilStore";
import React, { useState, useRef, useEffect } from 'react';

// Debug: confirm this module loads and whether useCouncilStore is visible at runtime
console.log('[Pakna] VisionCouncil loaded', { time: new Date().toISOString(), useCouncilStoreType: typeof useCouncilStore });

const VISION_API = '/api/vision-council';

const modelLabels = {
  llava: 'LLaVA 7B',
};

export default function VisionCouncil() {
  const setView = useCouncilStore((s) => s.setView);
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [prompt, setPrompt] = useState('');
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [llavaStream, setLlavaStream] = useState<string[]>([]);
  const [synthesis, setSynthesis] = useState<string[]>([]);
  const [llavaStatus, setLlavaStatus] = useState<string>('idle');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sseRef = useRef<EventSource | null>(null);

  const handleImageChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setError(null);
    const file = e.target.files?.[0];
    if (file) {
      setImage(file);
      setImagePreview(URL.createObjectURL(file));
    }
  };

  const handlePromptChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setError(null);
    setPrompt(e.target.value);
  };

  // Auto-start council when both image and prompt are set
  // Only auto-start if image/prompt change and there is no error or sessionId
  const lastImagePrompt = useRef<{ image: File | null; prompt: string }>({ image: null, prompt: '' });
  useEffect(() => {
    if (
      image &&
      prompt &&
      !sessionId &&
      !error &&
      (lastImagePrompt.current.image !== image || lastImagePrompt.current.prompt !== prompt)
    ) {
      lastImagePrompt.current = { image, prompt };
      handleStartCouncil();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [image, prompt, sessionId, error]);

  const handleUpload = async () => {
    if (!image) return;
    const formData = new FormData();
    formData.append('image', image);
    try {
      const res = await fetch(`${VISION_API}/upload/`, {
        method: 'POST',
        body: formData,
      });
      if (!res.ok) throw new Error('Image upload failed');
      const data = await res.json();
      return data.image_id;
    } catch (err: any) {
      setError(err.message || 'Image upload failed');
      setLoading(false);
      return null;
    }
  };

  const handleStartCouncil = async () => {
    setLoading(true);
    setError(null);
    const imageId = await handleUpload();
    if (!imageId || !prompt) {
      setLoading(false);
      return;
    }
    try {
      const res = await fetch(`${VISION_API}/stream/start/`, {
        method: 'POST',
        body: JSON.stringify({ image_id: imageId, prompt }),
        headers: { 'Content-Type': 'application/json' },
      });
      if (!res.ok) throw new Error('Failed to start council');
      const data = await res.json();
      setSessionId(data.session_id);
      startStream(data.session_id);
    } catch (err: any) {
      setError(err.message || 'Failed to start council');
      setLoading(false);
    }
  };

  const startStream = (id: string) => {
    if (sseRef.current) sseRef.current.close();
    const es = new EventSource(`${VISION_API}/stream/?id=${id}`);
    sseRef.current = es;
    // Test hook: when running e2e, tests can set `window.__PAKNA_TEST_FAKE_SSE = true`
    // to simulate a short burst of SSE events for deterministic UI tests.
    try {
      // @ts-ignore
      if ((window as any).__PAKNA_TEST_FAKE_SSE) {
        setTimeout(() => {
          setLlavaStatus('running');
          setLlavaStream(['foo', 'bar']);
          setLlavaStatus('completed');
          setLlavaStream(['llava-answer']);
          setSynthesis(['final']);
          setLoading(false);
        }, 150);
      }
    } catch {
      // ignore when window isn't available
    }
    es.onmessage = (event) => {
      // Not used, all events are custom
    };
    es.addEventListener('model_start', () => {
      setLlavaStatus('running');
      setLlavaStream([]);
      setLoading(true);
    });
    es.addEventListener('model_token', (e: any) => {
      try {
        const { token } = JSON.parse(e.data);
        setLlavaStream((prev) => [...prev, token]);
      } catch {}
    });
    es.addEventListener('model_done', () => {
      setLlavaStatus('completed');
    });
    es.addEventListener('model_answer', (e: any) => {
      const { answer } = JSON.parse(e.data);
      setLlavaStream([answer]);
      setLlavaStatus('completed');
      setLoading(false);
    });
    // Optionally, keep synthesis events for future use
    es.addEventListener('synthesis_start', () => {
      setSynthesis([]);
      setLoading(true);
    });
    es.addEventListener('synthesis_token', (e: any) => {
      const { token } = JSON.parse(e.data);
      setSynthesis((prev) => [...prev, token]);
    });
    es.addEventListener('synthesis_done', (e: any) => {
      setLoading(false);
    });
    es.addEventListener('error', (e: any) => {
      setError('Streaming error');
      setLoading(false);
    });
  };

  const handleReset = () => {
    setImage(null);
    setImagePreview(null);
    setPrompt('');
    setSessionId(null);
    setLlavaStream([]);
    setSynthesis([]);
    setLlavaStatus('idle');
    setError(null);
    setLoading(false);
    if (sseRef.current) sseRef.current.close();
  };

  return (
    <div className="vision-council-container max-w-lg mx-auto p-10 bg-gradient-to-br from-council-blue/10 via-white/90 to-council-green/10 rounded-3xl shadow-2xl mt-10 border-2 border-council-blue">
      <div className="flex items-center mb-6">
        <button
          className="mr-4 px-3 py-1 rounded-lg bg-council-blue text-white font-bold shadow hover:bg-council-green transition-colors"
          onClick={() => {
            if (window && window.__PAKNA_TEST_FAKE_SSE) return; // test mode
            setView('chat');
          }}
        >
          ← Back
        </button>
        <h2 className="text-3xl font-extrabold text-council-blue flex items-center gap-2">
          <svg className="w-8 h-8 text-council-blue drop-shadow" fill="none" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2" /><path d="M8 12l2 2 4-4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
          <span className="bg-gradient-to-r from-council-blue to-council-green bg-clip-text text-transparent">LLaVA 7B Visual Language Model</span>
        </h2>
      </div>
      <div className="flex flex-col gap-6 mb-6">
        <label className="block">
          <span className="text-base font-semibold text-council-text">Upload Image</span>
          <input type="file" accept="image/*,.dcm" onChange={handleImageChange} className="block mt-2 text-sm" />
        </label>
        {imagePreview && (
          <div className="flex flex-col items-start gap-2">
            <img src={imagePreview} alt="Preview" className="rounded-lg border max-w-xs shadow" />
            <button onClick={handleReset} className="text-xs text-council-muted hover:text-council-blue rounded-md border border-council-border px-2 py-1 transition-colors">Clear</button>
          </div>
        )}
        <label className="block">
          <span className="text-base font-semibold text-council-text">Prompt</span>
          <input type="text" value={prompt} onChange={handlePromptChange} placeholder="Describe or ask about the image..." className="w-full mt-2 px-3 py-2 border rounded-lg bg-council-panel/30 border-council-border focus:outline-none focus:ring-2 focus:ring-council-blue text-base" />
        </label>
      </div>
      {error && <div className="mb-4 p-3 bg-red-50 text-red-700 rounded-lg border border-red-200 font-medium">{error}</div>}
      {loading && (
        <div className="mb-4 flex items-center gap-3 text-council-blue animate-pulse">
          <svg className="w-6 h-6 animate-spin" fill="none" viewBox="0 0 24 24"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8z"></path></svg>
          <span className="font-semibold text-lg">Analyzing...</span>
        </div>
      )}
      <div className="vision-council-panels grid grid-cols-1 gap-6 mt-6">
        <div className="vision-council-panel rounded-2xl border-2 border-council-blue bg-white/80 p-7 shadow-md">
          <h4 className="font-bold mb-2 text-council-blue text-xl tracking-wide">LLaVA 7B Output</h4>
          <div className="mb-2 text-xs text-council-muted">Status: <span className={`font-bold ${llavaStatus==='completed' ? 'text-council-green' : llavaStatus==='running' ? 'text-council-blue' : 'text-council-muted'}`}>{llavaStatus}</span></div>
          <div className="vision-council-stream min-h-[2.5em] text-base bg-council-panel/40 rounded-lg p-3 text-council-text">
            {llavaStream.map((token, i) => (
              <span key={i}>{token} </span>
            ))}
          </div>
        </div>
      </div>
      {/* No action buttons, Regenerate removed. */}
      <div className="mt-8 text-xs text-council-muted text-center">
        <strong>Disclaimer:</strong> This system provides informational analysis only. No medical diagnosis.
      </div>
    </div>
  );
}
