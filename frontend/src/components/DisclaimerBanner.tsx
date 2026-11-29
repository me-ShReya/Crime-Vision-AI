export default function DisclaimerBanner({ compact = false }: { compact?: boolean }) {
  return (
    <div
      className={`flex items-start gap-2.5 rounded-md border border-warn/30 bg-warn/[0.07] ${
        compact ? "px-3 py-2" : "px-4 py-2.5"
      }`}
    >
      <span className="mt-0.5 text-warn" aria-hidden>
        ⚠
      </span>
      <p className="text-[12.5px] leading-relaxed text-amber-200/90">
        <span className="font-semibold text-amber-200">Decision support only.</span>{" "}
        Every output is an automated investigative lead. None of it is a forensic
        determination, an identification, or grounds for action without review by a
        qualified examiner.
      </p>
    </div>
  );
}
