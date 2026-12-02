import { useCallback, useMemo } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  AudioLines,
  Fingerprint,
  ScanFace,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  UserX,
} from "lucide-react";
import { api } from "../api/client";
import type { Evidence, Result } from "../api/types";
import { useAuthedBlob } from "../hooks/useAuthedBlob";
import ReviewControls from "./ReviewControls";
import TiltCard from "./TiltCard";

interface SuspectMatchCardProps {
  evidence: Evidence[];
  results: Result[];
  selectedEvidence: Evidence | null;
  onReview: (resultId: number, status: "VERIFIED_LEAD" | "DISMISSED") => Promise<void>;
  onRunIdentityCheck?: (evidenceId: number) => Promise<void>;
  busy?: boolean;
}

function RadialGauge({
  score,
  tone,
}: {
  score: number | null | undefined;
  tone: "danger" | "ok" | "warn";
}) {
  const pct =
    typeof score === "number" && Number.isFinite(score)
      ? Math.max(0, Math.min(100, score * 100))
      : 0;
  const radius = 44;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference * (1 - pct / 100);

  const strokeColor =
    tone === "danger"
      ? "#EF4444"
      : tone === "ok"
        ? "#10B981"
        : "#F59E0B";

  return (
    <div className="relative flex h-28 w-28 shrink-0 items-center justify-center">
      <svg className="h-28 w-28 -rotate-90" viewBox="0 0 108 108">
        <circle
          cx="54"
          cy="54"
          r={radius}
          fill="none"
          stroke="rgba(148, 163, 184, 0.16)"
          strokeWidth="8"
        />
        <motion.circle
          cx="54"
          cy="54"
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth="8"
          strokeLinecap="round"
          strokeDasharray={circumference}
          initial={{ strokeDashoffset: circumference }}
          animate={{ strokeDashoffset: offset }}
          transition={{ duration: 1.0, ease: "easeOut" }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="font-mono text-lg font-bold text-slate-100">
          {typeof score === "number" ? `${pct.toFixed(1)}%` : "N/A"}
        </span>
        <span className="font-mono text-[9.5px] uppercase tracking-wider text-slate-400">
          Match
        </span>
      </div>
    </div>
  );
}

function EvidenceThumbnail({
  evidence,
  results,
}: {
  evidence: Evidence | null;
  results: Result[];
}) {
  const cropArtifact = useMemo(() => {
    if (!evidence) return null;
    for (const r of results) {
      if (r.evidence_id !== evidence.id) continue;
      const crop = r.artifacts.find(
        (a) => a.kind === "crop" || a.kind === "keyframe" || a.kind === "signal",
      );
      if (crop) return crop;
    }
    return null;
  }, [evidence, results]);

  const loader = useCallback(() => {
    if (!evidence) return Promise.reject(new Error("no evidence"));
    if (cropArtifact) return api.artifactBlob(evidence.id, cropArtifact.name);
    if (evidence.modality === "IMAGE") return api.evidenceBlob(evidence.id);
    return Promise.reject(new Error("no visual preview"));
  }, [evidence, cropArtifact]);

  const { url } = useAuthedBlob(
    evidence && (cropArtifact || evidence.modality === "IMAGE") ? loader : null,
  );

  if (!evidence) {
    return (
      <div className="flex h-36 items-center justify-center rounded-xl border border-slate-400/15 bg-[#090D16]/70 text-xs text-slate-500">
        No source media
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border border-slate-400/20 bg-[#090D16]/80">
      <div className="flex items-center justify-between border-b border-slate-400/15 px-3 py-1.5 font-mono text-[10px] text-slate-400">
        <span>UPLOADED EVIDENCE</span>
        <span>#{evidence.id}</span>
      </div>
      {url ? (
        <img
          src={url}
          alt={evidence.original_filename}
          className="h-36 w-full object-cover"
        />
      ) : (
        <div className="flex h-36 flex-col items-center justify-center gap-2 p-4 text-center">
          {evidence.modality === "AUDIO" ? (
            <AudioLines className="h-8 w-8 text-emerald-300" />
          ) : (
            <ScanFace className="h-8 w-8 text-cyan-300" />
          )}
          <span className="truncate font-mono text-[11px] text-slate-300">
            {evidence.original_filename}
          </span>
        </div>
      )}
    </div>
  );
}

export default function SuspectMatchCard({
  evidence,
  results,
  selectedEvidence,
  onReview,
  onRunIdentityCheck,
  busy = false,
}: SuspectMatchCardProps) {
  const identityResult = useMemo(() => {
    const matching = results.filter(
      (r) =>
        r.module_name === "identity_match" || r.module_name === "face_match",
    );
    if (selectedEvidence) {
      const forSelected = matching.find(
        (r) => r.evidence_id === selectedEvidence.id,
      );
      if (forSelected) return forSelected;
    }
    return (
      matching.find((r) => r.prediction_label === "IDENTITY_VERIFIED") ??
      matching[0] ??
      null
    );
  }, [results, selectedEvidence]);

  const targetEvidence = useMemo(() => {
    if (identityResult) {
      return (
        evidence.find((e) => e.id === identityResult.evidence_id) ??
        selectedEvidence
      );
    }
    return selectedEvidence;
  }, [evidence, identityResult, selectedEvidence]);

  const canRunIdentity =
    targetEvidence &&
    (targetEvidence.modality === "IMAGE" ||
      targetEvidence.modality === "VIDEO" ||
      targetEvidence.modality === "AUDIO");

  const isMatch =
    identityResult?.prediction_label === "IDENTITY_VERIFIED" ||
    identityResult?.prediction_label === "MATCH";
  const isInconclusive =
    identityResult?.prediction_label === "IDENTITY_INCONCLUSIVE" ||
    identityResult?.prediction_label === "INCONCLUSIVE";

  const outputs = identityResult?.metrics.outputs;
  const analyses = outputs?.analyses ?? {};
  const profile = outputs?.profile;
  const cosine = outputs?.cosine;
  const subjectId = outputs?.subject_id ? String(outputs.subject_id) : "—";

  const displayScore =
    identityResult?.confidence ??
    (typeof cosine === "number" ? cosine : null) ??
    analyses.face?.score ??
    analyses.voice?.score ??
    null;

  return (
    <section id="section-suspect" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <span className="label text-cyan-400">
            03 · Biometric Database Verification
          </span>
          <h2 className="mt-1 text-xl font-bold text-slate-100">
            Suspect &amp; Database Verification Panel
          </h2>
          <p className="text-xs text-slate-400">
            Compares detected faces and voiceprints against the enrolled
            biometric reference using ArcFace R50 &amp; ECAPA-TDNN cosine
            similarity.
          </p>
        </div>

        {canRunIdentity && onRunIdentityCheck && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void onRunIdentityCheck(targetEvidence.id)}
            className="btn-ghost !py-1.5 !text-xs"
          >
            <Fingerprint className="h-3.5 w-3.5 text-cyan-300" />
            {busy ? "Verifying…" : "Run Biometric Verification"}
          </button>
        )}
      </div>

      {!identityResult ? (
        <div className="panel flex flex-col items-center justify-center gap-3 p-8 text-center">
          <div className="grid h-12 w-12 place-items-center rounded-2xl border border-slate-400/20 bg-slate-800/60 text-cyan-300">
            <ScanFace className="h-6 w-6" />
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-200">
              Awaiting Biometric Verification Run
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-400">
              Upload or select an Image, Video, or Audio evidence file and run
              the{" "}
              <span className="font-mono text-cyan-300">identity_match</span>{" "}
              or <span className="font-mono text-cyan-300">face_match</span>{" "}
              module to compare against the biometric reference.
            </p>
          </div>
        </div>
      ) : isMatch ? (
        <motion.div
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
        >
          <TiltCard
            intensity={3}
            className="overflow-hidden rounded-2xl border border-red-500/50 bg-gradient-to-br from-[#1E293B]/90 via-[#191524]/90 to-[#0F172A]/95 shadow-crimson-glow backdrop-blur-xl"
          >
            {/* High-contrast alert header */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-red-500/30 bg-red-500/15 px-5 py-3">
              <div className="flex items-center gap-2.5">
                <span className="grid h-8 w-8 place-items-center rounded-lg border border-red-400/50 bg-red-500/20 text-red-300">
                  <ShieldAlert className="h-4 w-4 animate-pulse" />
                </span>
                <div>
                  <span className="font-mono text-xs font-bold tracking-wider text-red-300">
                    SUSPECT MATCH CONFIRMED
                  </span>
                  <p className="text-[11px] text-red-200/80">
                    Biometric threshold exceeded — requires examiner review
                  </p>
                </div>
              </div>

              <ReviewControls
                result={identityResult}
                canReview
                onReview={(status) => onReview(identityResult.id, status)}
              />
            </div>

            <div className="grid gap-5 p-5 lg:grid-cols-[1.2fr_auto_1.2fr]">
              {/* Left: Side-by-side Evidence vs Database */}
              <div className="grid gap-3 sm:grid-cols-2">
                <EvidenceThumbnail
                  evidence={targetEvidence}
                  results={results}
                />

                <div className="flex flex-col justify-between rounded-xl border border-emerald-400/30 bg-[#090D16]/85 p-3">
                  <div className="flex items-center justify-between border-b border-slate-400/15 pb-1.5 font-mono text-[10px] text-emerald-300">
                    <span>ENROLLED RECORD</span>
                    <span>{subjectId}</span>
                  </div>
                  <div className="my-auto flex flex-col items-center py-3 text-center">
                    <div className="grid h-14 w-14 place-items-center rounded-full border border-emerald-400/40 bg-emerald-500/15 text-emerald-300">
                      <UserCheck className="h-7 w-7" />
                    </div>
                    <p className="mt-2 text-sm font-bold text-white">
                      {profile?.display_name ?? "Verified Enrolled Subject"}
                    </p>
                    <span className="mt-1 inline-flex items-center gap-1 rounded-full border border-red-400/40 bg-red-500/15 px-2 py-0.5 font-mono text-[10px] text-red-300">
                      HIGH-PRIORITY MATCH
                    </span>
                  </div>
                  <div className="font-mono text-[10px] text-slate-400">
                    Model: {identityResult.metrics.model.name}
                  </div>
                </div>
              </div>

              {/* Center: Radial Confidence Gauge */}
              <div className="flex flex-col items-center justify-center rounded-xl border border-slate-400/15 bg-[#090D16]/75 px-6 py-4">
                <RadialGauge score={displayScore} tone="danger" />
                <div className="mt-2 space-y-1 text-center font-mono text-[10.5px]">
                  {Object.entries(analyses).map(([channel, info]) => (
                    <div
                      key={channel}
                      className="flex items-center justify-center gap-2 text-slate-300"
                    >
                      <span className="uppercase text-slate-500">
                        {channel}:
                      </span>
                      <span className="text-emerald-300">
                        {typeof info.score === "number"
                          ? `${(info.score * 100).toFixed(1)}%`
                          : "N/A"}
                      </span>
                    </div>
                  ))}
                  {typeof cosine === "number" && (
                    <div className="text-emerald-300">
                      Cosine: {cosine.toFixed(3)}
                    </div>
                  )}
                </div>
              </div>

              {/* Right: Profile Details */}
              <div className="space-y-3 rounded-xl border border-slate-400/15 bg-[#090D16]/75 p-4">
                <div className="flex items-center justify-between">
                  <span className="label text-cyan-400">
                    Subject Profile Metadata
                  </span>
                  <span className="chip border-amber-400/35 bg-amber-500/10 text-amber-300">
                    {identityResult.metrics.model.provenance}
                  </span>
                </div>

                {profile ? (
                  <>
                    <dl className="grid grid-cols-[120px_1fr] gap-y-1.5 text-xs">
                      <dt className="text-slate-500">Full Name</dt>
                      <dd className="font-semibold text-slate-100">
                        {profile.display_name ?? "—"}
                      </dd>
                      <dt className="text-slate-500">Subject ID</dt>
                      <dd className="font-mono text-cyan-300">{subjectId}</dd>
                      {Object.entries(profile.details ?? {}).map(([k, v]) => (
                        <div key={k} className="contents">
                          <dt className="capitalize text-slate-500">
                            {k.replaceAll("_", " ")}
                          </dt>
                          <dd className="text-slate-200">{String(v)}</dd>
                        </div>
                      ))}
                    </dl>
                    {profile.disclaimer && (
                      <p className="rounded-lg border border-amber-400/25 bg-amber-500/10 px-2.5 py-1.5 text-[11px] leading-relaxed text-amber-200/90">
                        {profile.disclaimer}
                      </p>
                    )}
                  </>
                ) : (
                  <p className="text-xs text-slate-300">
                    1:1 facial comparison verified above match threshold (
                    {outputs?.thresholds?.match ?? "—"}).
                  </p>
                )}
              </div>
            </div>
          </TiltCard>
        </motion.div>
      ) : (
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          className="panel overflow-hidden"
        >
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-400/15 bg-slate-800/40 px-5 py-3">
            <div className="flex items-center gap-2.5">
              <span
                className={`grid h-8 w-8 place-items-center rounded-lg border ${
                  isInconclusive
                    ? "border-amber-400/40 bg-amber-500/15 text-amber-300"
                    : "border-slate-400/30 bg-slate-700/40 text-slate-300"
                }`}
              >
                {isInconclusive ? (
                  <AlertTriangle className="h-4 w-4" />
                ) : (
                  <UserX className="h-4 w-4" />
                )}
              </span>
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  No Known Database Match — Logged as Unidentified Person of
                  Interest
                </h3>
                <p className="font-mono text-[11px] text-slate-400">
                  Verdict: {identityResult.prediction_label ?? "UNVERIFIED"}
                </p>
              </div>
            </div>

            <ReviewControls
              result={identityResult}
              canReview
              onReview={(status) => onReview(identityResult.id, status)}
            />
          </div>

          <div className="grid items-center gap-4 p-5 sm:grid-cols-[200px_auto_1fr]">
            <EvidenceThumbnail evidence={targetEvidence} results={results} />
            <div className="flex justify-center">
              <RadialGauge
                score={displayScore}
                tone={isInconclusive ? "warn" : "ok"}
              />
            </div>
            <div className="space-y-2 text-xs text-slate-300">
              <div className="flex flex-wrap gap-2">
                {Object.entries(analyses).map(([channel, info]) => (
                  <span
                    key={channel}
                    className="chip border-slate-400/20 bg-[#090D16]/70 font-mono text-slate-300"
                  >
                    {channel}:{" "}
                    <span className="text-cyan-300">
                      {typeof info.score === "number"
                        ? `${(info.score * 100).toFixed(1)}%`
                        : "n/a"}
                    </span>
                    <span className="text-slate-500">({info.status})</span>
                  </span>
                ))}
              </div>
              <p className="text-slate-400">
                No enrolled biometric profile was released. Face and voice
                channels fell below the verification threshold or were
                inconclusive.
              </p>
              <div className="flex items-center gap-1.5 font-mono text-[10.5px] text-emerald-300/90">
                <ShieldCheck className="h-3.5 w-3.5" />
                Privacy-preserving gate active: unverified records remain locked.
              </div>
            </div>
          </div>
        </motion.div>
      )}
    </section>
  );
}
