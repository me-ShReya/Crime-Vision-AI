import { useState } from "react";

/**
 * Before/after comparison. Used for original versus ELA, not for enhancement:
 * nothing here invents pixels, it only reveals recompression residue.
 */
export default function OverlaySlider({
  before,
  after,
  beforeLabel = "Original",
  afterLabel = "ELA overlay",
}: {
  before: string;
  after: string;
  beforeLabel?: string;
  afterLabel?: string;
}) {
  const [position, setPosition] = useState(50);

  return (
    <div className="space-y-2">
      <div className="relative overflow-hidden rounded-md border border-white/10 bg-black">
        <img src={before} alt={beforeLabel} className="block w-full" />
        <div
          className="absolute inset-0 overflow-hidden"
          style={{ clipPath: `inset(0 ${100 - position}% 0 0)` }}
        >
          <img src={after} alt={afterLabel} className="block w-full" />
        </div>
        <div
          className="pointer-events-none absolute inset-y-0 w-0.5 bg-accent"
          style={{ left: `${position}%` }}
        />
        <span className="absolute left-2 top-2 rounded bg-black/60 px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-slate-300">
          {afterLabel}
        </span>
        <span className="absolute right-2 top-2 rounded bg-black/60 px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-slate-300">
          {beforeLabel}
        </span>
      </div>
      <input
        type="range"
        min={0}
        max={100}
        value={position}
        onChange={(event) => setPosition(Number(event.target.value))}
        className="w-full accent-[#3b82f6]"
        aria-label="Comparison position"
      />
    </div>
  );
}
