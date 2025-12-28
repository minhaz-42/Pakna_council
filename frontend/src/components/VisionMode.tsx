import { useCouncilStore } from "../store/councilStore";

export function VisionMode() {
  const { vision } = useCouncilStore();

  if (!vision.imageDataUrl && !vision.fallbackReason) {
    return null;
  }

  return (
    <div className="flex items-center gap-2 rounded-md border px-3 py-1.5 text-xs font-semibold">
      {vision.fallbackReason ? (
        <>
          <div className="h-2 w-2 rounded-full bg-yellow-500" />
          <span className="text-yellow-300">VISION FALLBACK</span>
          <span className="text-council-muted">{vision.fallbackReason}</span>
        </>
      ) : (
        <>
          <div className="h-2 w-2 rounded-full bg-blue-500" />
          <span className="text-blue-300">VISION MODE</span>
          {vision.imageWidth > 0 && (
            <span className="text-council-muted">
              {vision.imageWidth}×{vision.imageHeight}
            </span>
          )}
          {vision.model && (
            <span className="text-council-muted text-[10px]">({vision.model})</span>
          )}
        </>
      )}
    </div>
  );
}
