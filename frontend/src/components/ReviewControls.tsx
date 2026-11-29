import { useState } from "react";
import type { Result, ReviewStatus } from "../api/types";

const BADGE: Record<ReviewStatus, string> = {
  PENDING_REVIEW: "border-white/15 bg-white/5 text-slate-400",
  VERIFIED_LEAD: "border-ok/40 bg-ok/10 text-emerald-300",
  DISMISSED: "border-slate-500/40 bg-slate-500/10 text-slate-400",
};

const LABEL: Record<ReviewStatus, string> = {
  PENDING_REVIEW: "Pending review",
  VERIFIED_LEAD: "Verified lead",
  DISMISSED: "Dismissed",
};

export default function ReviewControls({
  result,
  canReview,
  onReview,
}: {
  result: Result;
  canReview: boolean;
  onReview: (status: "VERIFIED_LEAD" | "DISMISSED") => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);

  const submit = async (status: "VERIFIED_LEAD" | "DISMISSED") => {
    setBusy(true);
    try {
      await onReview(status);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className={`chip ${BADGE[result.review_status]}`}>
        {LABEL[result.review_status]}
      </span>
      {canReview && (
        <>
          <button
            className="btn-ghost !px-2.5 !py-1 !text-[12px]"
            disabled={busy}
            onClick={() => void submit("VERIFIED_LEAD")}
          >
            ✓ Verified lead
          </button>
          <button
            className="btn-ghost !px-2.5 !py-1 !text-[12px]"
            disabled={busy}
            onClick={() => void submit("DISMISSED")}
          >
            ✕ Dismiss
          </button>
        </>
      )}
    </div>
  );
}
