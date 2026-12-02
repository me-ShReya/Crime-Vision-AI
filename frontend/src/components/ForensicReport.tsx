import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { jsPDF } from "jspdf";
import {
  AlertTriangle,
  Clock,
  Download,
  ExternalLink,
  FileCheck2,
  Fingerprint,
  History,
  Loader2,
  ShieldCheck,
  Swords,
} from "lucide-react";
import { api, formatBytes, formatDate, shortHash } from "../api/client";
import type {
  AuditEntry,
  CaseSummary,
  Evidence,
  ReportInfo,
  Result,
  TimelineResponse,
} from "../api/types";
import { MODULE_LABELS } from "../api/types";
import AuditTable from "./AuditTable";
import ResultCard from "./ResultCard";

interface ForensicReportProps {
  caseRecord: CaseSummary;
  evidence: Evidence[];
  results: Result[];
  timeline: TimelineResponse | null;
  audit: AuditEntry[];
  onReview: (resultId: number, status: "VERIFIED_LEAD" | "DISMISSED") => Promise<void>;
}

function buildClientPdf(
  caseRecord: CaseSummary,
  evidence: Evidence[],
  results: Result[],
  timeline: TimelineResponse | null,
) {
  const doc = new jsPDF({ unit: "pt", format: "a4" });
  const margin = 42;
  const maxWidth = 510;
  let y = 48;

  const ensureSpace = (needed = 40) => {
    if (y + needed > 790) {
      doc.addPage();
      y = 48;
    }
  };

  const addHeading = (text: string) => {
    ensureSpace(32);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(12);
    doc.setTextColor(6, 130, 160);
    doc.text(text, margin, y);
    y += 16;
    doc.setDrawColor(200, 210, 220);
    doc.line(margin, y - 10, margin + maxWidth, y - 10);
  };

  const addLine = (text: string, mono = false) => {
    doc.setFont(mono ? "courier" : "helvetica", "normal");
    doc.setFontSize(mono ? 8.5 : 9.5);
    doc.setTextColor(35, 45, 60);
    const wrapped = doc.splitTextToSize(text, maxWidth);
    ensureSpace(wrapped.length * 13 + 6);
    doc.text(wrapped, margin, y);
    y += wrapped.length * 13 + 3;
  };

  doc.setFont("helvetica", "bold");
  doc.setFontSize(17);
  doc.setTextColor(15, 23, 42);
  doc.text("CRIME VISION AI — FORENSIC INVESTIGATION REPORT", margin, y);
  y += 20;

  doc.setFont("courier", "normal");
  doc.setFontSize(9);
  doc.setTextColor(80, 95, 115);
  doc.text(
    `CASE ${caseRecord.case_number} | GENERATED ${new Date().toISOString()}`,
    margin,
    y,
  );
  y += 18;

  addLine(
    "DISCLAIMER: Decision support only. Every automated output is an investigative lead requiring review by a qualified forensic examiner.",
  );
  y += 6;

  addHeading("1. CASE METADATA");
  addLine(`Title: ${caseRecord.title}`);
  addLine(`Status: ${caseRecord.status} | Lead Officer: ${caseRecord.lead_officer_name ?? "Unassigned"}`);
  addLine(`Created: ${formatDate(caseRecord.created_at)}`);
  if (caseRecord.summary) addLine(`Summary: ${caseRecord.summary}`);
  y += 6;

  addHeading(`2. EVIDENCE CUSTODY (${evidence.length} ITEM(S))`);
  if (!evidence.length) {
    addLine("No evidence artifacts ingested.");
  } else {
    evidence.forEach((ev) => {
      addLine(
        `#${ev.id} [${ev.modality}] ${ev.original_filename} (${formatBytes(ev.file_size)})`,
      );
      addLine(`   SHA-256: ${ev.sha256_hash}`, true);
    });
  }
  y += 6;

  addHeading(`3. AI MODULE VERDICTS & FINDINGS (${results.length})`);
  if (!results.length) {
    addLine("No completed analysis results recorded.");
  } else {
    results.forEach((res) => {
      const conf =
        typeof res.confidence === "number"
          ? `${(res.confidence * 100).toFixed(1)}%`
          : "N/A";
      addLine(
        `• ${MODULE_LABELS[res.module_name] ?? res.module_name}: ${res.prediction_label ?? "NO LABEL"} (Confidence: ${conf}) [${res.review_status}]`,
      );
      const out = res.metrics.outputs;
      if (out.summary) addLine(`  Summary: ${String(out.summary)}`);
      if (out.brief) addLine(`  Brief: ${String(out.brief)}`);
      if (out.profile?.display_name) {
        addLine(`  Matched Profile: ${out.profile.display_name}`);
      }
      if (out.flagged_frames?.length) {
        addLine(
          `  Flagged Frames: ${out.flagged_frames.map((f) => `${f.cls}@${f.t}s`).join(", ")}`,
        );
      }
    });
  }
  y += 6;

  if (timeline?.events.length) {
    addHeading(`4. FORENSIC TIMELINE (${timeline.events.length} EVENT(S))`);
    timeline.events.slice(0, 15).forEach((ev) => {
      addLine(`[${ev.timestamp}] #${ev.evidence_id} ${ev.module}: ${ev.summary}`);
    });
  }

  doc.save(`${caseRecord.case_number}-forensic-report.pdf`);
}

export default function ForensicReport({
  caseRecord,
  evidence,
  results,
  timeline,
  audit,
  onReview,
}: ForensicReportProps) {
  const [downloading, setDownloading] = useState(false);
  const [reportInfo, setReportInfo] = useState<ReportInfo | null>(null);
  const [reportNote, setReportNote] = useState<string | null>(null);
  const [activeSubTab, setActiveSubTab] = useState<"summary" | "findings" | "audit">(
    "summary",
  );

  const summary = useMemo(() => {
    const deepfakeResults = results.filter(
      (r) => r.module_name === "image_verify" || r.module_name === "audio_scan",
    );
    const suspectResults = results.filter(
      (r) => r.module_name === "identity_match" || r.module_name === "face_match",
    );
    const weaponResults = results.filter(
      (r) => r.module_name === "video_scan" || r.module_name === "scene_3d",
    );
    const fusion = results.find((r) => r.module_name === "evidence_fusion");

    const detectedClasses: Record<string, number> = {};
    let flaggedCount = 0;
    weaponResults.forEach((r) => {
      Object.entries(r.metrics.outputs.classes ?? {}).forEach(([k, v]) => {
        detectedClasses[k] = (detectedClasses[k] ?? 0) + Number(v);
      });
      flaggedCount += r.metrics.outputs.flagged_frames?.length ?? 0;
    });

    const syntheticAlert = deepfakeResults.some((r) =>
      /SYNTHETIC|SPECTRAL_ANOMALY|INCONCLUSIVE/.test(r.prediction_label ?? ""),
    );
    const suspectVerified = suspectResults.some((r) =>
      /IDENTITY_VERIFIED|MATCH/.test(r.prediction_label ?? ""),
    );

    return {
      deepfakeResults,
      suspectResults,
      weaponResults,
      fusion,
      detectedClasses,
      flaggedCount,
      syntheticAlert,
      suspectVerified,
    };
  }, [results]);

  const handleDownloadPdf = async () => {
    setDownloading(true);
    setReportNote(null);
    try {
      const info = await api.generateReport(caseRecord.id);
      setReportInfo(info);
      const blob = await api.reportBlob(caseRecord.id, info.artifact_id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = info.filename;
      a.click();
      URL.revokeObjectURL(url);
      setReportNote(`Downloaded hash-stamped PDF (${shortHash(info.sha256)})`);
    } catch {
      // Fallback to client-side jsPDF export if server PDF is unavailable
      buildClientPdf(caseRecord, evidence, results, timeline);
      setReportNote("Generated & downloaded client-side Forensic PDF (jsPDF).");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <section id="section-report" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <span className="label text-cyan-400">
            05 · Court-Ready Documentation
          </span>
          <h2 className="mt-1 text-xl font-bold text-slate-100">
            Forensic Analysis Report &amp; PDF Export
          </h2>
          <p className="text-xs text-slate-400">
            Consolidated investigative findings, chain-of-custody hashes,
            examiner review controls, and one-click PDF dossier export.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/reports/${caseRecord.id}`}
            className="btn-ghost !py-2 !text-xs"
          >
            <ExternalLink className="h-3.5 w-3.5 text-cyan-300" />
            Full Dossier View
          </Link>
          <button
            type="button"
            onClick={() => buildClientPdf(caseRecord, evidence, results, timeline)}
            className="btn-ghost !py-2 !text-xs"
          >
            <Download className="h-3.5 w-3.5 text-emerald-300" />
            Quick PDF (jsPDF)
          </button>
          <motion.button
            whileHover={{ scale: 1.02 }}
            whileTap={{ scale: 0.98 }}
            type="button"
            disabled={downloading}
            onClick={() => void handleDownloadPdf()}
            className="btn-primary !py-2 !text-xs shadow-cyan-glow"
          >
            {downloading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <FileCheck2 className="h-4 w-4" />
            )}
            {downloading ? "Compiling Dossier…" : "Download Forensic PDF Report"}
          </motion.button>
        </div>
      </div>

      {reportNote && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-400/35 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          <span className="flex items-center gap-2 font-mono">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            {reportNote}
          </span>
          {reportInfo && (
            <span className="font-mono text-[10.5px] text-emerald-300/80">
              {formatBytes(reportInfo.bytes)}
            </span>
          )}
        </div>
      )}

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap items-center gap-1 border-b border-slate-400/15">
        {(
          [
            ["summary", "Executive Report Summary"],
            ["findings", `Detailed Module Findings (${results.length})`],
            ["audit", `Chain of Custody Audit (${audit.length})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setActiveSubTab(key)}
            className={`-mb-px border-b-2 px-3.5 py-2 text-xs font-medium transition ${
              activeSubTab === key
                ? "border-cyan-400 text-cyan-200"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {activeSubTab === "summary" && (
        <div className="grid gap-4 lg:grid-cols-2">
          {/* 1. Case Metadata */}
          <div className="panel-glow p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-slate-400/15 pb-2">
              <span className="label text-cyan-400">Case Metadata &amp; Custody</span>
              <span className="font-mono text-xs text-cyan-300">
                {caseRecord.case_number}
              </span>
            </div>
            <dl className="grid grid-cols-[120px_1fr] gap-y-1.5 text-xs">
              <dt className="text-slate-500">Title</dt>
              <dd className="font-medium text-slate-100">{caseRecord.title}</dd>
              <dt className="text-slate-500">Status</dt>
              <dd className="font-mono text-slate-200">{caseRecord.status}</dd>
              <dt className="text-slate-500">Lead Builder</dt>
              <dd className="text-slate-200">
                {caseRecord.lead_officer_name ?? "—"}
              </dd>
              <dt className="text-slate-500">Opened</dt>
              <dd className="font-mono text-slate-300">
                {formatDate(caseRecord.created_at)}
              </dd>
              <dt className="text-slate-500">Artifacts</dt>
              <dd className="font-mono text-slate-200">
                {evidence.length} file(s) · {results.length} result(s) ·{" "}
                {caseRecord.pending_reviews} pending review
              </dd>
            </dl>
          </div>

          {/* 2. Integrity & Deepfake Verdict */}
          <div className="panel-glow p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-slate-400/15 pb-2">
              <span className="label text-cyan-400">
                Evidence Integrity &amp; Deepfake Verdict
              </span>
              <span
                className={`chip font-mono ${
                  summary.syntheticAlert
                    ? "border-amber-400/40 bg-amber-500/15 text-amber-300"
                    : "border-emerald-400/40 bg-emerald-500/15 text-emerald-300"
                }`}
              >
                {summary.deepfakeResults.length
                  ? summary.syntheticAlert
                    ? "ANOMALY / SYNTHETIC SIGNAL"
                    : "NO SYNTHETIC INDICATOR"
                  : "PENDING SCREENING"}
              </span>
            </div>
            {summary.deepfakeResults.length ? (
              <div className="space-y-2 text-xs">
                {summary.deepfakeResults.map((r) => (
                  <div
                    key={r.id}
                    className="rounded-lg border border-slate-400/15 bg-[#090D16]/70 px-3 py-2"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-slate-200">
                        {MODULE_LABELS[r.module_name] ?? r.module_name}
                      </span>
                      <span className="font-mono text-[11px] text-cyan-300">
                        {r.prediction_label}
                      </span>
                    </div>
                    {r.metrics.outputs.transcript && (
                      <p className="mt-1 line-clamp-2 text-[11px] text-slate-400">
                        Transcript: “{r.metrics.outputs.transcript}”
                      </p>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                Run image verification or audio screening to populate deepfake
                &amp; manipulation verdicts.
              </p>
            )}
          </div>

          {/* 3. Suspect Verification Summary */}
          <div className="panel-glow p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-slate-400/15 pb-2">
              <span className="flex items-center gap-1.5 label text-cyan-400">
                <Fingerprint className="h-3.5 w-3.5" />
                Suspect Database Summary
              </span>
              <span
                className={`chip font-mono ${
                  summary.suspectVerified
                    ? "border-red-500/40 bg-red-500/15 text-red-300"
                    : "border-slate-400/20 bg-slate-800/60 text-slate-300"
                }`}
              >
                {summary.suspectVerified ? "MATCH CONFIRMED" : "UNVERIFIED / PENDING"}
              </span>
            </div>
            {summary.suspectResults.length ? (
              <div className="space-y-2 text-xs">
                {summary.suspectResults.map((r) => (
                  <div
                    key={r.id}
                    className="flex items-center justify-between rounded-lg border border-slate-400/15 bg-[#090D16]/70 px-3 py-2"
                  >
                    <div>
                      <p className="font-medium text-slate-100">
                        {r.metrics.outputs.profile?.display_name ??
                          r.prediction_label ??
                          "Biometric Screen"}
                      </p>
                      <p className="font-mono text-[10.5px] text-slate-400">
                        {r.module_name} · review: {r.review_status}
                      </p>
                    </div>
                    <span className="font-mono text-xs font-bold text-cyan-300">
                      {typeof r.confidence === "number"
                        ? `${(r.confidence * 100).toFixed(1)}%`
                        : "—"}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                No biometric verification results recorded yet.
              </p>
            )}
          </div>

          {/* 4. Weapon & Scene Object Inventory */}
          <div className="panel-glow p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-slate-400/15 pb-2">
              <span className="flex items-center gap-1.5 label text-cyan-400">
                <Swords className="h-3.5 w-3.5" />
                Weapon &amp; Scene Object Inventory
              </span>
              {summary.flaggedCount > 0 && (
                <span className="chip border-red-500/45 bg-red-500/15 font-mono text-red-300">
                  <AlertTriangle className="h-3 w-3" />
                  {summary.flaggedCount} Flagged Frame(s)
                </span>
              )}
            </div>
            {Object.keys(summary.detectedClasses).length ? (
              <div className="flex flex-wrap gap-2">
                {Object.entries(summary.detectedClasses).map(([cls, count]) => (
                  <span
                    key={cls}
                    className="chip border-cyan-400/25 bg-cyan-500/10 font-mono text-cyan-200"
                  >
                    {cls}
                    <span className="text-slate-400">×{count}</span>
                  </span>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                No weapon or scene objects detected yet.
              </p>
            )}
          </div>

          {/* 5. Timeline & Key Anomaly Findings */}
          <div className="panel-glow p-4 space-y-3 lg:col-span-2">
            <div className="flex items-center justify-between border-b border-slate-400/15 pb-2">
              <span className="flex items-center gap-1.5 label text-cyan-400">
                <Clock className="h-3.5 w-3.5" />
                Timeline &amp; Cross-Modal Synthesis
              </span>
              <span className="font-mono text-[10.5px] text-slate-400">
                {timeline?.events.length ?? 0} indexed event(s)
              </span>
            </div>

            {summary.fusion?.metrics.outputs.brief && (
              <div className="rounded-xl border border-cyan-400/25 bg-cyan-500/10 p-3 text-xs leading-relaxed text-slate-200">
                <span className="mb-1 block font-mono text-[10px] uppercase tracking-wider text-cyan-300">
                  Multimodal Fusion Brief
                </span>
                {String(summary.fusion.metrics.outputs.brief)}
              </div>
            )}

            {timeline?.events.length ? (
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {timeline.events.slice(0, 6).map((ev, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border border-slate-400/15 bg-[#090D16]/75 p-2.5 text-xs"
                  >
                    <p className="font-mono text-[10px] text-cyan-400">
                      {ev.timestamp}
                    </p>
                    <p className="mt-0.5 font-medium text-slate-200">
                      #{ev.evidence_id} · {ev.module}
                    </p>
                    <p className="mt-1 line-clamp-2 text-[11px] text-slate-400">
                      {ev.summary}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                Timeline events will appear automatically as analyses complete.
              </p>
            )}
          </div>
        </div>
      )}

      {activeSubTab === "findings" && (
        <div className="space-y-3">
          {results.map((result) => (
            <ResultCard
              key={result.id}
              result={result}
              canReview
              onReview={onReview}
            />
          ))}
          {!results.length && (
            <div className="panel p-8 text-center text-xs text-slate-500">
              No detailed findings yet. Run an analysis module in the workspace
              above.
            </div>
          )}
        </div>
      )}

      {activeSubTab === "audit" && (
        <div className="panel overflow-hidden">
          <div className="panel-head">
            <span className="flex items-center gap-2 label">
              <History className="h-3.5 w-3.5 text-cyan-400" />
              Append-Only Chain-of-Custody Log
            </span>
          </div>
          <AuditTable entries={audit} />
        </div>
      )}
    </section>
  );
}
