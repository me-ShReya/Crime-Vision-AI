import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, formatBytes, formatDate, shortHash } from "../api/client";
import type {
  AuditEntry,
  CaseDetail,
  CCTVFrameResponse,
  ChatMessage,
  DeploymentInfo,
  Evidence,
  Result,
  TimelineResponse,
} from "../api/types";
import { MODULES_BY_MODALITY, MODULE_LABELS } from "../api/types";
import AuditTable from "../components/AuditTable";
import DisclaimerBanner from "../components/DisclaimerBanner";
import JobProgress from "../components/JobProgress";
import ModalityBadge from "../components/ModalityBadge";
import ResultCard from "../components/ResultCard";
import { useJobPolling } from "../hooks/useJobPolling";

type Tab = "evidence" | "results" | "intelligence" | "audit";

export default function CaseWorkspace() {
  const { caseId } = useParams();
  const id = Number(caseId);

  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [results, setResults] = useState<Result[]>([]);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [tab, setTab] = useState<Tab>("evidence");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [jobIds, setJobIds] = useState<number[]>([]);
  const { jobs, polling } = useJobPolling(jobIds);

  const [selected, setSelected] = useState<number | null>(null);
  const [pairId, setPairId] = useState<number | null>(null);
  const [modules, setModules] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [reporting, setReporting] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteTitle, setPasteTitle] = useState("Investigation note");
  const [pasteBody, setPasteBody] = useState("");
  const [pasting, setPasting] = useState(false);

  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [timeline, setTimeline] = useState<TimelineResponse | null>(null);

  const [camera, setCamera] = useState("camera-01");
  const [frameResult, setFrameResult] = useState<CCTVFrameResponse | null>(null);
  const [frameBusy, setFrameBusy] = useState(false);
  const [deployment, setDeployment] = useState<DeploymentInfo | null>(null);

  const load = useCallback(async () => {
    try {
      const [nextDetail, nextResults, nextAudit] = await Promise.all([
        api.getCase(id),
        api.results(id),
        api.audit(id),
      ]);
      setDetail(nextDetail);
      setResults(nextResults);
      setAudit(nextAudit);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load case");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  // When the last polled job reaches a terminal state, refresh derived data once.
  const wasPolling = useRef(false);
  useEffect(() => {
    if (wasPolling.current && !polling && jobIds.length) {
      void load();
      setJobIds([]);
    }
    wasPolling.current = polling;
  }, [polling, jobIds.length, load]);

  useEffect(() => {
    if (tab === "intelligence" && !timeline) void loadTimeline();
    if (tab === "intelligence" && !deployment) void loadDeployment();
  }, [tab, timeline, deployment, id]);

  const evidence = detail?.evidence ?? [];
  const selectedEvidence = useMemo(
    () => evidence.find((item) => item.id === selected) ?? null,
    [evidence, selected],
  );

  const allowedModules = selectedEvidence
    ? MODULES_BY_MODALITY[selectedEvidence.modality]
    : [];
  const imageEvidence = evidence.filter((item) => item.modality === "IMAGE");

  const pick = (item: Evidence) => {
    setSelected(item.id);
    setModules(
      MODULES_BY_MODALITY[item.modality].filter(
        (m) => m !== "face_match" && m !== "identity_match",
      ),
    );
    setPairId(null);
  };

  const upload = async (file: File) => {
    setUploading(true);
    setError(null);
    try {
      const created = await api.uploadEvidence(id, file);
      setNotice(`${created.original_filename} ingested · SHA-256 recorded`);
      await load();
      pick(created);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Upload failed");
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  const paste = async () => {
    if (!pasteTitle.trim() || !pasteBody.trim()) return;
    setPasting(true);
    setError(null);
    try {
      const created = await api.ingestText(id, {
        title: pasteTitle.trim(),
        text: pasteBody,
      });
      setNotice(`Pasted note ingested · SHA-256 recorded`);
      setPasteBody("");
      setPasteOpen(false);
      await load();
      pick(created);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not paste note");
    } finally {
      setPasting(false);
    }
  };

  const ask = async () => {
    if (!question.trim() || chatBusy) return;
    const asked = question.trim();
    setQuestion("");
    setChatBusy(true);
    setChatMessages((current) => [...current, { role: "user", content: asked }]);
    try {
      const response = await api.caseChat(id, {
        question: asked,
        history: chatMessages.slice(-6),
      });
      setChatMessages((current) => [
        ...current,
        { role: "assistant", content: response.answer },
      ]);
    } catch (cause) {
      setChatMessages((current) => [
        ...current,
        {
          role: "assistant",
          content: cause instanceof Error ? cause.message : "Chat failed",
        },
      ]);
    } finally {
      setChatBusy(false);
    }
  };

  const loadTimeline = async () => {
    try {
      setTimeline(await api.caseTimeline(id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load timeline");
    }
  };

  const loadDeployment = async () => {
    try {
      setDeployment(await api.deployment());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load deployment status");
    }
  };

  const analyseFrame = async (file: File | undefined) => {
    if (!file || frameBusy) return;
    setFrameBusy(true);
    setError(null);
    try {
      const frame = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
          const value = String(reader.result ?? "");
          resolve(value.slice(value.indexOf(",") + 1));
        };
        reader.onerror = () => reject(new Error("Could not read the frame"));
        reader.readAsDataURL(file);
      });
      setFrameResult(
        await api.cctvFrame({ case_id: id, frame, camera: camera.trim() || "camera-01" }),
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Frame analysis failed");
    } finally {
      setFrameBusy(false);
    }
  };

  const runAnalysis = async () => {
    if (!selectedEvidence || !modules.length) return;
    setSubmitting(true);
    setError(null);
    try {
      const response = await api.analyze({
        evidence_id: selectedEvidence.id,
        modules,
        pair_evidence_id: modules.includes("face_match") ? pairId : null,
      });
      setJobIds(response.job_ids);
      setNotice(`Queued ${response.job_ids.length} job(s) on CPU`);
      setTab("results");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not queue analysis");
    } finally {
      setSubmitting(false);
    }
  };

  const review = async (resultId: number, status: "VERIFIED_LEAD" | "DISMISSED") => {
    try {
      const updated = await api.review(resultId, status);
      setResults((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      void load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Review failed");
    }
  };

  const verify = async (evidenceId: number) => {
    try {
      const check = await api.verifyEvidence(evidenceId);
      setNotice(
        check.status === "MATCH"
          ? `Integrity verified · ${shortHash(check.actual_sha256)}`
          : `HASH MISMATCH · expected ${shortHash(check.expected_sha256)}`,
      );
      void load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Verification failed");
    }
  };

  const report = async () => {
    setReporting(true);
    setError(null);
    try {
      const info = await api.generateReport(id);
      const blob = await api.reportBlob(id, info.artifact_id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = info.filename;
      anchor.click();
      URL.revokeObjectURL(url);
      setNotice(`Dossier generated · SHA-256 ${shortHash(info.sha256)}`);
      void load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Report generation failed");
    } finally {
      setReporting(false);
    }
  };

  if (loading) {
    return <p className="text-sm text-slate-500">Loading case…</p>;
  }

  if (!detail) {
    return (
      <div className="panel p-6">
        <p className="text-sm text-red-300">{error ?? "Case not found"}</p>
        <Link to="/cases" className="mt-3 inline-block text-[12.5px] text-accent-soft">
          ← Back to cases
        </Link>
      </div>
    );
  }

  const { case: record } = detail;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link to="/cases" className="text-[11.5px] text-slate-500 hover:text-slate-300">
            ← Cases
          </Link>
          <h1 className="mt-1 text-lg font-semibold text-slate-100">
            <span className="mr-2 font-mono text-[13px] text-accent-soft">
              {record.case_number}
            </span>
            {record.title}
          </h1>
          <p className="mt-1 max-w-3xl text-[12.5px] leading-relaxed text-slate-500">
            {record.summary ?? "No summary recorded."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="chip border-white/15 bg-white/5 text-slate-400">
            {record.status.replace("_", " ")}
          </span>
          <span className="chip border-white/15 bg-white/5 text-slate-400">
            {record.evidence_count} evidence
          </span>
          <span className="chip border-warn/40 bg-warn/10 text-amber-300">
            {record.pending_reviews} pending review
          </span>
          <button className="btn-ghost" onClick={() => void report()} disabled={reporting}>
            {reporting ? "Building…" : "↓ Dossier PDF"}
          </button>
        </div>
      </div>

      <DisclaimerBanner compact />

      {notice && (
        <p className="rounded-md border border-ok/30 bg-ok/[0.07] px-3 py-2 text-[12px] text-emerald-300">
          {notice}
        </p>
      )}
      {error && (
        <p className="rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-[12px] text-red-300">
          {error}
        </p>
      )}

      <div className="flex gap-1 border-b border-white/10">
        {(
          [
            ["evidence", `Evidence (${evidence.length})`],
            ["results", `Results (${results.length})`],
            ["intelligence", "Intelligence"],
            ["audit", `Audit (${audit.length})`],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`-mb-px border-b-2 px-3 py-2 text-[12.5px] transition ${
              tab === key
                ? "border-accent text-slate-100"
                : "border-transparent text-slate-500 hover:text-slate-300"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "evidence" && (
        <div className="grid gap-4 lg:grid-cols-[1.35fr_1fr]">
          <div className="panel overflow-hidden">
            <div className="panel-head">
              <span className="label">Evidence register</span>
              <div>
                <input
                  ref={fileInput}
                  type="file"
                  className="hidden"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) void upload(file);
                  }}
                />
                <div className="flex gap-2">
                  <button
                    className="btn-ghost !px-2.5 !py-1 !text-[12px]"
                    onClick={() => setPasteOpen((open) => !open)}
                  >
                    + Paste text
                  </button>
                  <button
                    className="btn-primary !px-2.5 !py-1 !text-[12px]"
                    onClick={() => fileInput.current?.click()}
                    disabled={uploading}
                  >
                    {uploading ? "Ingesting…" : "+ Upload"}
                  </button>
                </div>
              </div>
            </div>

            {pasteOpen && (
              <div className="space-y-2 border-b border-white/10 bg-white/[0.02] p-4">
                <input
                  className="input"
                  value={pasteTitle}
                  onChange={(event) => setPasteTitle(event.target.value)}
                  placeholder="Note title"
                />
                <textarea
                  className="input min-h-[120px] w-full resize-y font-mono text-[11.5px]"
                  value={pasteBody}
                  onChange={(event) => setPasteBody(event.target.value)}
                  placeholder="Paste witness note, Log, or free text…"
                />
                <div className="flex items-center justify-between gap-3">
                  <p className="text-[10.5px] text-slate-500">
                    Stored as immutable DOC evidence with SHA-256.
                  </p>
                  <button
                    className="btn-primary !px-2.5 !py-1 !text-[12px]"
                    onClick={() => void paste()}
                    disabled={pasting || !pasteBody.trim()}
                  >
                    {pasting ? "Ingesting…" : "Ingest note"}
                  </button>
                </div>
              </div>
            )}

            <table className="w-full text-left text-[12.5px]">
              <thead className="bg-white/[0.03] text-[10.5px] uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-2 font-medium">File</th>
                  <th className="px-4 py-2 font-medium">Modality</th>
                  <th className="px-4 py-2 text-right font-medium">Size</th>
                  <th className="px-4 py-2 font-medium">SHA-256</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody>
                {evidence.map((item) => (
                  <tr
                    key={item.id}
                    className={`table-row cursor-pointer ${
                      selected === item.id ? "bg-accent/[0.08]" : ""
                    }`}
                    onClick={() => pick(item)}
                  >
                    <td className="max-w-[240px] truncate px-4 py-2.5 text-slate-200">
                      {item.original_filename}
                      <span className="ml-2 font-mono text-[10px] text-slate-600">
                        #{item.id}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <ModalityBadge modality={item.modality} />
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-[11.5px] text-slate-400">
                      {formatBytes(item.file_size)}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[10.5px] text-slate-500">
                      {shortHash(item.sha256_hash)}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        className="text-[11px] text-accent-soft hover:underline"
                        onClick={(event) => {
                          event.stopPropagation();
                          void verify(item.id);
                        }}
                      >
                        verify
                      </button>
                    </td>
                  </tr>
                ))}
                {!evidence.length && (
                  <tr>
                    <td colSpan={5} className="px-4 py-10 text-center text-slate-500">
                      No evidence. Upload a file to begin.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="space-y-4">
            <div className="panel">
              <div className="panel-head">
                <span className="label">Run analysis</span>
                {selectedEvidence && (
                  <span className="font-mono text-[10.5px] text-slate-500">
                    evidence #{selectedEvidence.id}
                  </span>
                )}
              </div>

              <div className="space-y-3 p-4">
                {!selectedEvidence && (
                  <p className="text-[12.5px] text-slate-500">
                    Select an evidence item to see the modules it supports.
                  </p>
                )}

                {selectedEvidence && (
                  <>
                    <p className="text-[12px] text-slate-400">
                      {selectedEvidence.original_filename}
                      <span className="ml-2 text-slate-600">
                        {formatDate(selectedEvidence.uploaded_at)}
                      </span>
                    </p>

                    <div className="space-y-1.5">
                      {allowedModules.map((module) => (
                        <label
                          key={module}
                          className="flex cursor-pointer items-center gap-2 rounded-md border border-white/10 bg-white/[0.02] px-2.5 py-2"
                        >
                          <input
                            type="checkbox"
                            className="accent-[#3b82f6]"
                            checked={modules.includes(module)}
                            onChange={(event) =>
                              setModules((current) =>
                                event.target.checked
                                  ? [...current, module]
                                  : current.filter((name) => name !== module),
                              )
                            }
                          />
                          <span className="text-[12.5px] text-slate-200">
                            {MODULE_LABELS[module]}
                          </span>
                        </label>
                      ))}
                      {!allowedModules.length && (
                        <p className="text-[12px] text-slate-500">
                          No module is registered for this modality.
                        </p>
                      )}
                    </div>

                    {modules.includes("face_match") && (
                      <div>
                        <label className="label mb-1 block" htmlFor="pair">
                          Compare against
                        </label>
                        <select
                          id="pair"
                          className="input"
                          value={pairId ?? ""}
                          onChange={(event) =>
                            setPairId(event.target.value ? Number(event.target.value) : null)
                          }
                        >
                          <option value="">Select a second image…</option>
                          {imageEvidence
                            .filter((item) => item.id !== selectedEvidence.id)
                            .map((item) => (
                              <option key={item.id} value={item.id}>
                                #{item.id} · {item.original_filename}
                              </option>
                            ))}
                        </select>
                        <p className="mt-1 text-[10.5px] text-slate-500">
                          1:1 verification only. No gallery search, no 1:N identification.
                        </p>
                      </div>
                    )}

                    <button
                      className="btn-primary w-full"
                      onClick={() => void runAnalysis()}
                      disabled={
                        submitting ||
                        !modules.length ||
                        (modules.includes("face_match") && !pairId)
                      }
                    >
                      {submitting ? "Queueing…" : `Run ${modules.length || ""} module(s)`}
                    </button>

                    {jobIds.length > 0 && (
                      <div className="space-y-2">
                        <JobProgress jobs={jobs} />
                        {polling && (
                          <p className="text-[10.5px] text-slate-500">
                            Running on CPU — this can take 10–40 s per module.
                          </p>
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>

            <div className="panel p-4">
              <p className="label mb-2">Custody</p>
              <dl className="space-y-1.5 text-[12px]">
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Opened</dt>
                  <dd className="text-slate-300">{formatDate(record.created_at)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Lead</dt>
                  <dd className="text-slate-300">{record.lead_officer_name ?? "—"}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Results</dt>
                  <dd className="text-slate-300">{record.result_count}</dd>
                </div>
              </dl>
            </div>
          </div>
        </div>
      )}

      {tab === "results" && (
        <div className="space-y-3">
          {jobs.length > 0 && <JobProgress jobs={jobs} />}
          {results.map((result) => (
            <ResultCard
              key={result.id}
              result={result}
              canReview
              onReview={review}
            />
          ))}
          {!results.length && (
            <div className="panel p-8 text-center">
              <p className="text-sm text-slate-500">
                No results yet. Select evidence and run a module.
              </p>
            </div>
          )}
        </div>
      )}

      {tab === "intelligence" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="panel flex min-h-[420px] flex-col">
            <div className="panel-head">
              <span className="label">Grounded case chat</span>
              <span className="font-mono text-[10.5px] text-slate-500">local model</span>
            </div>
            <div className="flex-1 space-y-2 overflow-y-auto p-4 text-[12.5px]">
              {!chatMessages.length && (
                <p className="text-slate-500">
                  Ask about the stored results. Answers are grounded in this case and
                  are decision support only.
                </p>
              )}
              {chatMessages.map((message, index) => (
                <div
                  key={index}
                  className={`rounded-md border px-3 py-2 ${
                    message.role === "user"
                      ? "border-accent/30 bg-accent/[0.07] text-slate-200"
                      : "border-white/10 bg-white/[0.02] text-slate-300"
                  }`}
                >
                  <span className="mr-2 text-[10px] uppercase tracking-wide text-slate-500">
                    {message.role}
                  </span>
                  {message.content}
                </div>
              ))}
            </div>
            <div className="flex gap-2 border-t border-white/10 p-3">
              <input
                className="input flex-1"
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") void ask();
                }}
                placeholder="What should the examiner review next?"
              />
              <button
                className="btn-primary !px-3 !text-[12px]"
                onClick={() => void ask()}
                disabled={chatBusy || !question.trim()}
              >
                {chatBusy ? "Thinking…" : "Ask"}
              </button>
            </div>
          </div>

          <div className="panel min-h-[420px]">
            <div className="panel-head">
              <span className="label">Forensic timeline</span>
              <button className="text-[11px] text-accent-soft" onClick={() => void loadTimeline()}>
                Refresh
              </button>
            </div>
            <div className="space-y-2 p-4 text-[12.5px]">
              {!timeline?.events.length && (
                <p className="text-slate-500">No indexed events yet.</p>
              )}
              {timeline?.events.map((event, index) => (
                <div key={index} className="rounded-md border border-white/10 bg-white/[0.02] px-3 py-2">
                  <p className="font-mono text-[10.5px] text-accent-soft">{event.timestamp}</p>
                  <p className="text-slate-300">
                    evidence #{event.evidence_id} · {event.module}
                  </p>
                  <p className="text-[11.5px] text-slate-500">{event.summary}</p>
                </div>
              ))}
              {timeline?.correlations.length ? (
                <p className="text-[11px] text-amber-300">
                  {timeline.correlations.length} candidate time link(s) — review required.
                </p>
              ) : null}
            </div>
          </div>

          <div className="panel min-h-[220px] lg:col-span-2">
            <div className="panel-head">
              <span className="label">CCTV frame check</span>
              <span className="font-mono text-[10.5px] text-slate-500">transient frame</span>
            </div>
            <div className="grid gap-3 p-4 text-[12.5px] sm:grid-cols-2">
              <div className="space-y-2">
                <input
                  className="input"
                  value={camera}
                  onChange={(event) => setCamera(event.target.value)}
                  placeholder="Camera identifier"
                />
                <input
                  type="file"
                  accept="image/jpeg,image/png"
                  className="input"
                  onChange={(event) => void analyseFrame(event.target.files?.[0])}
                />
                <p className="text-[10.5px] text-slate-500">
                  {frameBusy
                    ? "Analysing…"
                    : "The frame is analysed in memory; only derived metadata and its SHA-256 are stored."}
                </p>
              </div>
              <div className="space-y-1">
                {!frameResult && <p className="text-slate-500">No frame analysed yet.</p>}
                {frameResult && (
                  <>
                    <p className="font-mono text-[10.5px] text-accent-soft">
                      SHA-256 {shortHash(frameResult.frame_sha256)}
                    </p>
                    <p className="text-slate-300">{frameResult.summary}</p>
                    <p className="text-[11px] text-slate-500">
                      {frameResult.detections.length} detection(s) · {frameResult.latency_ms} ms
                    </p>
                    <p className="text-[10.5px] text-amber-300">{frameResult.disclaimer}</p>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="panel min-h-[160px] lg:col-span-2">
            <div className="panel-head">
              <span className="label">Deployment</span>
              <button className="text-[11px] text-accent-soft" onClick={() => void loadDeployment()}>
                Refresh
              </button>
            </div>
            <div className="grid gap-2 p-4 text-[12px] sm:grid-cols-2 lg:grid-cols-4">
              <p className="text-slate-300">
                <span className="text-slate-500">Mode: </span>
                {deployment?.mode ?? "—"}
              </p>
              <p className="text-slate-300">
                <span className="text-slate-500">Broker: </span>
                {deployment?.broker ?? "—"}
              </p>
              <p className="text-slate-300">
                <span className="text-slate-500">Database: </span>
                {deployment?.database ?? "—"}
              </p>
              <p className="text-slate-300">
                <span className="text-slate-500">Queued: </span>
                {deployment?.queue_depth ?? "—"}
              </p>
              <p className="text-[11px] text-slate-500 sm:col-span-2 lg:col-span-4">
                {deployment?.disclaimer ?? "Deployment telemetry unavailable."}
              </p>
            </div>
          </div>
        </div>
      )}

      {tab === "audit" && (
        <div className="panel overflow-hidden">
          <div className="panel-head">
            <span className="label">Chain of custody</span>
            <span className="font-mono text-[10.5px] text-slate-500">
              append-only
            </span>
          </div>
          <AuditTable entries={audit} />
        </div>
      )}
    </div>
  );
}
