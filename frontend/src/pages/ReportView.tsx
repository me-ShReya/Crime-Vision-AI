import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, FileCheck2, Loader2, ShieldCheck } from "lucide-react";
import { api, formatBytes, formatDate, shortHash } from "../api/client";
import type { CaseDetail, ReportInfo, Result } from "../api/types";
import { MODULE_LABELS } from "../api/types";
import DisclaimerBanner from "../components/DisclaimerBanner";
import ProvenanceChip from "../components/ProvenanceChip";

/**
 * Dossier preview. The PDF is the artefact of record; this page exists so the
 * examiner can read what will be stamped before generating it.
 */
export default function ReportView() {
  const { caseId } = useParams();
  const id = Number(caseId);

  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [results, setResults] = useState<Result[]>([]);
  const [report, setReport] = useState<ReportInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([api.getCase(id), api.results(id)])
      .then(([nextDetail, nextResults]) => {
        setDetail(nextDetail);
        setResults(nextResults);
      })
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : "Load failed"),
      );
  }, [id]);

  const generate = async () => {
    setBusy(true);
    setError(null);
    try {
      const info = await api.generateReport(id);
      setReport(info);
      const blob = await api.reportBlob(id, info.artifact_id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = info.filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Generation failed");
    } finally {
      setBusy(false);
    }
  };

  if (!detail) {
    return (
      <div className="mx-auto max-w-[1200px] p-6 text-sm text-slate-400">
        {error ?? "Loading forensic dossier…"}
      </div>
    );
  }

  const { case: record, evidence } = detail;

  return (
    <div className="mx-auto max-w-[1200px] space-y-5 px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link
            to={`/cases/${id}`}
            className="inline-flex items-center gap-1.5 text-xs text-cyan-400 hover:text-cyan-300"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Command Center
          </Link>
          <h1 className="mt-1 text-xl font-bold text-slate-100">
            Forensic Dossier Preview
          </h1>
          <p className="font-mono text-xs text-slate-400">
            {record.case_number} · {record.title}
          </p>
        </div>
        <button
          className="btn-primary !text-xs"
          onClick={() => void generate()}
          disabled={busy}
        >
          {busy ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <FileCheck2 className="h-4 w-4" />
          )}
          {busy ? "Generating…" : "Generate Hash-Stamped PDF"}
        </button>
      </div>

      <DisclaimerBanner />

      {report && (
        <div className="rounded-xl border border-emerald-400/35 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-200">
          <p className="flex items-center gap-2 font-semibold">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            {report.filename}
          </p>
          <p className="mt-1 font-mono text-[11px] text-emerald-300/90">
            SHA-256 {report.sha256}
          </p>
          <p className="mt-0.5 font-mono text-[11px] text-emerald-300/75">
            {formatBytes(report.bytes)} · {formatDate(report.generated_at)}
          </p>
        </div>
      )}

      {error && (
        <p className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-xs text-red-300">
          {error}
        </p>
      )}

      <section className="panel p-5">
        <h2 className="label text-cyan-400">1 · Case Metadata</h2>
        <dl className="mt-3 grid gap-x-6 gap-y-2 text-xs sm:grid-cols-2">
          <div className="flex gap-2">
            <dt className="w-28 shrink-0 text-slate-500">Case number</dt>
            <dd className="font-mono text-cyan-300">{record.case_number}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="w-28 shrink-0 text-slate-500">Status</dt>
            <dd className="font-mono text-slate-200">
              {record.status.replace("_", " ")}
            </dd>
          </div>
          <div className="flex gap-2">
            <dt className="w-28 shrink-0 text-slate-500">Lead builder</dt>
            <dd className="text-slate-200">{record.lead_officer_name ?? "—"}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="w-28 shrink-0 text-slate-500">Opened</dt>
            <dd className="font-mono text-slate-200">
              {formatDate(record.created_at)}
            </dd>
          </div>
          <div className="flex gap-2 sm:col-span-2">
            <dt className="w-28 shrink-0 text-slate-500">Summary</dt>
            <dd className="text-slate-300">{record.summary ?? "—"}</dd>
          </div>
        </dl>
      </section>

      <section className="panel overflow-hidden">
        <div className="panel-head">
          <h2 className="label text-cyan-400">
            2 · Evidence Custody ({evidence.length})
          </h2>
        </div>
        <table className="w-full text-left text-xs">
          <thead className="bg-white/[0.03] font-mono text-[10.5px] uppercase tracking-wider text-slate-400">
            <tr>
              <th className="px-4 py-2 font-medium">#</th>
              <th className="px-4 py-2 font-medium">File</th>
              <th className="px-4 py-2 font-medium">Modality</th>
              <th className="px-4 py-2 font-medium">SHA-256</th>
              <th className="px-4 py-2 text-right font-medium">Size</th>
            </tr>
          </thead>
          <tbody>
            {evidence.map((item) => (
              <tr key={item.id} className="table-row">
                <td className="px-4 py-2 font-mono text-slate-500">{item.id}</td>
                <td className="px-4 py-2 text-slate-200">
                  {item.original_filename}
                </td>
                <td className="px-4 py-2 font-mono text-cyan-300">
                  {item.modality}
                </td>
                <td className="px-4 py-2 font-mono text-[10.5px] text-slate-400">
                  {item.sha256_hash}
                </td>
                <td className="px-4 py-2 text-right font-mono text-slate-400">
                  {formatBytes(item.file_size)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="panel overflow-hidden">
        <div className="panel-head">
          <h2 className="label text-cyan-400">
            3 · Findings ({results.length})
          </h2>
        </div>
        <div className="divide-y divide-slate-400/10">
          {results.map((result) => (
            <div key={result.id} className="px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-slate-100">
                  {MODULE_LABELS[result.module_name] ?? result.module_name}
                </span>
                <span className="chip border-cyan-400/25 bg-cyan-500/10 font-mono text-cyan-200">
                  {result.prediction_label ?? "NO LABEL"}
                </span>
                <span className="font-mono text-[10.5px] text-slate-400">
                  evidence #{result.evidence_id} ·{" "}
                  {typeof result.confidence === "number"
                    ? `${(result.confidence * 100).toFixed(0)}%`
                    : "no calibrated score"}
                </span>
                <ProvenanceChip provenance={result.metrics.model.provenance} />
                <span className="ml-auto font-mono text-[10.5px] text-slate-400">
                  {result.review_status.replace("_", " ")}
                </span>
              </div>
              {result.metrics.limitations.length > 0 && (
                <ul className="mt-1.5 space-y-0.5">
                  {result.metrics.limitations.map((limitation, index) => (
                    <li
                      key={index}
                      className="text-[11px] leading-relaxed text-slate-400"
                    >
                      • {limitation}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
          {!results.length && (
            <p className="px-4 py-6 text-center text-xs text-slate-500">
              No findings recorded.
            </p>
          )}
        </div>
      </section>

      <p className="pb-4 font-mono text-[11px] leading-relaxed text-slate-500">
        The generated PDF embeds each finding&apos;s SHA-256 of the case snapshot
        at generation time. It is hash-stamped for tamper evidence, not
        cryptographically signed.
        {report && ` Last generated ${shortHash(report.sha256)}.`}
      </p>
    </div>
  );
}
