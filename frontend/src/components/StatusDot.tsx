type Props = {
  status: "idle" | "processing" | "completed" | "error";
};

export function StatusDot({ status }: Props) {
  const cls =
    status === "processing"
      ? "bg-council-green"
      : status === "completed"
        ? "bg-council-green"
        : status === "error"
          ? "bg-council-red"
          : "bg-council-muted";

  return <span className={`inline-block h-2.5 w-2.5 rounded-full ${cls}`} />;
}
