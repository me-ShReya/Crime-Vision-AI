const STYLES: Record<string, { className: string; hint: string }> = {
  pretrained: {
    className: "border-accent/40 bg-accent/10 text-accent-soft",
    hint: "Published checkpoint, unmodified",
  },
  "published-coefficients": {
    className: "border-ok/40 bg-ok/10 text-emerald-300",
    hint: "Reimplemented published coefficients",
  },
  "synthetic-demo": {
    className: "border-warn/40 bg-warn/10 text-amber-300",
    hint: "Fitted on generated data — demonstration only",
  },
  heuristic: {
    className: "border-slate-500/40 bg-slate-500/10 text-slate-300",
    hint: "Deterministic signal processing, no learned model",
  },
  trained: {
    className: "border-warn/40 bg-warn/10 text-amber-300",
    hint: "Trained locally on research-only data — prototype, not validated",
  },
  enrolled: {
    className: "border-warn/40 bg-warn/10 text-amber-300",
    hint: "1:1 verification against a consented demo enrollment — not an official record",
  },
};

export default function ProvenanceChip({ provenance }: { provenance: string }) {
  const key = provenance.split(":")[0];
  const style = STYLES[key] ?? STYLES.heuristic;
  return (
    <span className={`chip ${style.className}`} title={style.hint}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {provenance}
    </span>
  );
}
