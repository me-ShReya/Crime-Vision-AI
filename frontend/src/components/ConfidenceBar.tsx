export default function ConfidenceBar({
  value,
  label = "Confidence",
}: {
  value: number | null | undefined;
  label?: string;
}) {
  const known = typeof value === "number" && Number.isFinite(value);
  const percent = known ? Math.round(value * 100) : null;

  return (
    <div className="min-w-[150px]">
      <div className="mb-1 flex items-baseline justify-between">
        <span className="label">{label}</span>
        <span
          className={`font-mono text-sm ${
            known ? "text-slate-200" : "text-slate-500"
          }`}
        >
          {percent === null ? "n/a" : `${percent}%`}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
        {percent !== null && (
          <div
            className={`h-full rounded-full ${
              percent >= 80
                ? "bg-danger"
                : percent >= 60
                  ? "bg-warn"
                  : "bg-accent"
            }`}
            style={{ width: `${percent}%` }}
          />
        )}
      </div>
      {percent === null && (
        <p className="mt-1 text-[10.5px] text-slate-500">
          This module does not produce a calibrated score.
        </p>
      )}
    </div>
  );
}
