type Props = {
  dataUrl: string;
  filename?: string;
  title?: string;
};

export function ImageMessage({ dataUrl, filename, title }: Props) {
  const name = filename || `pakna-image-${Date.now()}.png`;
  const heading = title || "Generated Image";

  return (
    <div className="rounded-xl border border-council-border bg-black/20 p-4">
      <div className="mb-2 flex items-center justify-between gap-3">
        <div className="text-xs font-semibold uppercase tracking-widest text-council-muted">
          {heading}
        </div>
        <a
          href={dataUrl}
          download={name}
          className="rounded-md border border-council-border px-3 py-1 text-xs text-council-muted hover:text-council-text"
        >
          Download
        </a>
      </div>
      <img
        src={dataUrl}
        alt={heading}
        className="w-full max-w-[780px] rounded-lg border border-council-border bg-black object-contain"
      />
    </div>
  );
}
