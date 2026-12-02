import type { Modality } from "../api/types";

const STYLES: Record<Modality, string> = {
  IMAGE: "border-sky-400/40 bg-sky-400/10 text-sky-300",
  VIDEO: "border-violet-400/40 bg-violet-400/10 text-violet-300",
  AUDIO: "border-emerald-400/40 bg-emerald-400/10 text-emerald-300",
  DNA: "border-rose-400/40 bg-rose-400/10 text-rose-300",
  DOC: "border-slate-400/40 bg-slate-400/10 text-slate-300",
};

const GLYPH: Record<Modality, string> = {
  IMAGE: "▣",
  VIDEO: "▶",
  AUDIO: "≋",
  DNA: "⌬",
  DOC: "▤",
};

export default function ModalityBadge({ modality }: { modality: Modality }) {
  return (
    <span className={`chip ${STYLES[modality]}`}>
      <span aria-hidden>{GLYPH[modality]}</span>
      {modality}
    </span>
  );
}
