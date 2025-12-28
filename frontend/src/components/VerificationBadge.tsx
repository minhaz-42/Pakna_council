import { useCouncilStore } from "../store/councilStore";

export function VerificationBadge() {
  const { verification } = useCouncilStore();

  if (verification.verified === null) {
    return null;
  }

  const isVerified = verification.verified;
  const confidence = (verification.confidence * 100).toFixed(0);

  return (
    <div title={verification.details || verification.reason || undefined} className="flex cursor-help items-center gap-2 rounded-md border px-3 py-1.5 text-xs font-semibold">
      {isVerified ? (
        <>
          <div className="h-2 w-2 rounded-full bg-green-500" />
          <span className="text-green-300">
            VERIFIED ({confidence}%)
          </span>
        </>
      ) : (
        <>
          <div className="h-2 w-2 rounded-full bg-yellow-500" />
          <span className="text-yellow-300">
            UNVERIFIED ({confidence}%)
          </span>
        </>
      )}
      {verification.reason && (
        <span className="ml-2 text-council-muted" title={verification.details}>
          {verification.reason.substring(0, 40)}
          {verification.reason.length > 40 ? "..." : ""}
        </span>
      )}
    </div>
  );
}
