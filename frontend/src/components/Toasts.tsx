import { useEffect } from "react";
import { useCouncilStore } from "../store/councilStore";

export function Toasts() {
  const { toasts, removeToast } = useCouncilStore();

  useEffect(() => {
    // No-op: mount side-effects can be added here if needed
  }, []);

  if (!toasts || toasts.length === 0) return null;

  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={`max-w-sm rounded-md px-3 py-2 text-sm shadow-md border ${
            t.type === "success"
              ? "bg-green-900 border-green-700"
              : t.type === "warning"
              ? "bg-yellow-900 border-yellow-700"
              : t.type === "error"
              ? "bg-red-900 border-red-700"
              : "bg-black/80 border-council-border"
          }`}
        >
          <div className="flex items-start justify-between gap-2">
            <div className="whitespace-pre-wrap text-[13px] leading-snug">{t.message}</div>
            <button
              onClick={() => removeToast(t.id)}
              className="ml-2 text-xs text-council-muted hover:text-council-text"
            >
              ✕
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
