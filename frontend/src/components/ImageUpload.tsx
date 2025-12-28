import { useState, useRef } from "react";
import { useCouncilStore } from "../store/councilStore";

export function ImageUpload() {
  const { setVisionImage, clearVisionImage, vision } = useCouncilStore();
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const MAX_SIZE_MB = 5;
  const MAX_SIZE_BYTES = MAX_SIZE_MB * 1024 * 1024;
  const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

  const handleFile = (file: File) => {
    setError(null);

    // Validate type
    if (!ALLOWED_TYPES.includes(file.type)) {
      setError(
        `Unsupported format. Allowed: ${ALLOWED_TYPES.map((t) => t.split("/")[1]).join(", ")}`
      );
      return;
    }

    // Validate size
    if (file.size > MAX_SIZE_BYTES) {
      setError(`File too large. Max ${MAX_SIZE_MB}MB`);
      return;
    }

    // Read as data URL
    const reader = new FileReader();
    reader.onload = (e) => {
      const dataUrl = e.target?.result as string;
      
      // Get image dimensions
      const img = new Image();
      img.onload = () => {
        setVisionImage(dataUrl, img.width, img.height, file.type);
      };
      img.onerror = () => {
        setError("Invalid image file");
      };
      img.src = dataUrl;
    };
    reader.onerror = () => {
      setError("Failed to read file");
    };
    reader.readAsDataURL(file);
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = () => {
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    
    const files = e.dataTransfer.files;
    if (files.length > 0) {
      handleFile(files[0]);
    }
  };

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.currentTarget.files;
    if (files?.length) {
      handleFile(files[0]);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      {vision.imageDataUrl ? (
        <div className="flex flex-col gap-2">
          <div className="text-xs font-semibold uppercase tracking-widest text-council-muted">
            Vision Image
          </div>
          <div className="relative rounded-lg border border-council-border overflow-hidden bg-black/25">
            <img
              src={vision.imageDataUrl}
              alt="Vision input"
              className="w-full h-auto max-h-[200px] object-cover"
            />
            <div className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/80 to-transparent px-3 py-2 text-xs text-council-muted">
              {vision.imageWidth}×{vision.imageHeight} • {vision.imageFormat}
            </div>
          </div>
          <button
            onClick={() => clearVisionImage()}
            className="text-xs text-council-muted hover:text-council-text rounded-md border border-council-border px-2 py-1"
          >
            Clear Image
          </button>
        </div>
      ) : (
        <>
          <div
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            className={`rounded-lg border-2 border-dashed px-4 py-6 text-center cursor-pointer transition-colors ${
              isDragging
                ? "border-council-blue bg-council-blue/10"
                : "border-council-border hover:border-council-blue"
            }`}
          >
            <div className="text-xs font-semibold uppercase tracking-widest text-council-muted mb-2">
              Vision Image
            </div>
            <div className="text-xs text-council-muted">
              Drag image here or click to select
            </div>
            <div className="text-xs text-council-muted mt-1">
              JPG, PNG, WebP • Max {MAX_SIZE_MB}MB
            </div>
          </div>
          <input
            ref={fileInputRef}
            type="file"
            accept={ALLOWED_TYPES.join(",")}
            onChange={handleInputChange}
            className="hidden"
          />
        </>
      )}

      {error && (
        <div className="rounded-md border border-council-red bg-council-red/10 px-3 py-2 text-xs text-council-red">
          {error}
        </div>
      )}
    </div>
  );
}
