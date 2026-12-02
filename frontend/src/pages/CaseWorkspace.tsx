import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { motion } from "framer-motion";
import { FolderOpen, Sparkles } from "lucide-react";
import { api, formatDate, shortHash } from "../api/client";
import type {
  AuditEntry,
  CaseDetail,
  ChatMessage,
  Evidence,
  Result,
  TimelineResponse,
} from "../api/types";
import CrimeScene3D from "../components/CrimeScene3D";
import DisclaimerBanner from "../components/DisclaimerBanner";
import EvidenceWorkspace from "../components/EvidenceWorkspace";
import ForensicChatDrawer from "../components/ForensicChatDrawer";
import ForensicReport from "../components/ForensicReport";
import HeroOverview3D from "../components/HeroOverview3D";
import type { LayoutOutletContext } from "../components/Layout";
import SaveHistoryPrompt from "../components/SaveHistoryPrompt";
import SectionStepper, {
  type SectionId,
  WORKFLOW_STEPS,
} from "../components/SectionStepper";
import SuspectMatchCard from "../components/SuspectMatchCard";
import { useJobPolling } from "../hooks/useJobPolling";
import {
  hideCaseFromHistory,
  markCaseSaved,
  upsertCaseHistoryMeta,
} from "../utils/caseHistory";

function loadChatThread(caseId: number | null): ChatMessage[] {
  if (!caseId) return [];
  try {
    const raw = sessionStorage.getItem(`cv_chat_${caseId}`);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export default function CaseWorkspace() {
  const { caseId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { cases, historyMeta, refreshCases, syncHistoryMeta } =
    useOutletContext<LayoutOutletContext>();

  const id = caseId ? Number(caseId) : null;
  const isNewMode = searchParams.get("new") === "1";

  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [results, setResults] = useState<Result[]>([]);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [timeline, setTimeline] = useState<TimelineResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(id));
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [selectedEvidenceId, setSelectedEvidenceId] = useState<number | null>(
    null,
  );
  const [jobIds, setJobIds] = useState<number[]>([]);
  const { jobs, polling } = useJobPolling(jobIds);

  const [uploading, setUploading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [quickBusy, setQuickBusy] = useState(false);

  const [activeSection, setActiveSection] = useState<SectionId>("overview");
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>(() =>
    loadChatThread(id),
  );

  // Sync chat thread when switching cases
  useEffect(() => {
    setChatMessages(loadChatThread(id));
  }, [id]);

  useEffect(() => {
    if (!id) return;
    try {
      sessionStorage.setItem(`cv_chat_${id}`, JSON.stringify(chatMessages));
    } catch {
      /* ignore */
    }
  }, [id, chatMessages]);

  const loadCase = useCallback(async () => {
    if (!id || Number.isNaN(id)) {
      setDetail(null);
      setResults([]);
      setAudit([]);
      setTimeline(null);
      setSelectedEvidenceId(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    try {
      const [nextDetail, nextResults, nextAudit, nextTimeline] =
        await Promise.all([
          api.getCase(id),
          api.results(id),
          api.audit(id),
          api.caseTimeline(id).catch(() => null),
        ]);
      setDetail(nextDetail);
      setResults(nextResults);
      setAudit(nextAudit);
      setTimeline(nextTimeline);
      setError(null);

      if (nextDetail.evidence.length > 0) {
        setSelectedEvidenceId((curr) =>
          nextDetail.evidence.some((e) => e.id === curr)
            ? curr
            : nextDetail.evidence[0].id,
        );
        upsertCaseHistoryMeta(id, {
          primaryModality: nextDetail.evidence[0].modality,
        });
        syncHistoryMeta();
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load case");
    } finally {
      setLoading(false);
    }
  }, [id, syncHistoryMeta]);

  useEffect(() => {
    setJobIds([]);
    setNotice(null);
    void loadCase();
  }, [loadCase]);

  // Refresh derived data when jobs complete
  const wasPolling = useRef(false);
  useEffect(() => {
    if (wasPolling.current && !polling && jobIds.length) {
      void loadCase();
      void refreshCases();
      setJobIds([]);
      setNotice("Forensic screening pipeline completed.");
    }
    wasPolling.current = polling;
  }, [polling, jobIds.length, loadCase, refreshCases]);

  // Track visible section for SectionStepper
  useEffect(() => {
    const ids: SectionId[] = WORKFLOW_STEPS.map((s) => s.id);
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio);
        if (visible[0]?.target?.id) {
          const sec = visible[0].target.id.replace("section-", "") as SectionId;
          if (ids.includes(sec)) setActiveSection(sec);
        }
      },
      { rootMargin: "-25% 0px -55% 0px", threshold: [0.15, 0.4] },
    );

    ids.forEach((secId) => {
      const el = document.getElementById(`section-${secId}`);
      if (el) observer.observe(el);
    });
    return () => observer.disconnect();
  }, [detail?.case.id, results.length]);

  const jumpToSection = (section: SectionId) => {
    setActiveSection(section);
    const el = document.getElementById(`section-${section}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const ensureCaseForIngest = async (labelHint: string): Promise<number> => {
    if (id) return id;
    const stamp = new Date().toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
    const cleanTitle = `Live Analysis — ${labelHint.slice(0, 48)} (${stamp})`;
    const created = await api.createCase({
      title: cleanTitle.length >= 3 ? cleanTitle : "New Forensic Investigation",
      summary: "Created from Live Forensic Analysis Workspace",
    });
    await refreshCases();
    return created.id;
  };

  const handleUploadFile = async (file: File) => {
    setUploading(true);
    setError(null);
    try {
      const targetCaseId = await ensureCaseForIngest(file.name);
      const created = await api.uploadEvidence(targetCaseId, file);
      upsertCaseHistoryMeta(targetCaseId, {
        primaryModality: created.modality,
      });
      syncHistoryMeta();
      setSelectedEvidenceId(created.id);
      setNotice(
        `${created.original_filename} ingested · SHA-256 ${shortHash(created.sha256_hash)}`,
      );
      if (!id) {
        navigate(`/cases/${targetCaseId}`, { replace: true });
      } else {
        await loadCase();
        await refreshCases();
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleIngestText = async (title: string, text: string) => {
    setError(null);
    const targetCaseId = await ensureCaseForIngest(title);
    const created = await api.ingestText(targetCaseId, { title, text });
    upsertCaseHistoryMeta(targetCaseId, { primaryModality: created.modality });
    syncHistoryMeta();
    setSelectedEvidenceId(created.id);
    setNotice(`Immutable DOC note ingested · SHA-256 recorded`);
    if (!id) {
      navigate(`/cases/${targetCaseId}`, { replace: true });
    } else {
      await loadCase();
      await refreshCases();
    }
  };

  const handleRunAnalysis = async (
    evidenceId: number,
    modules: string[],
    pairEvidenceId: number | null,
  ) => {
    if (!modules.length) return;
    setSubmitting(true);
    setError(null);
    try {
      const resp = await api.analyze({
        evidence_id: evidenceId,
        modules,
        pair_evidence_id: modules.includes("face_match") ? pairEvidenceId : null,
      });
      setJobIds(resp.job_ids);
      setNotice(`Queued ${resp.job_ids.length} forensic job(s) on CPU`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not queue jobs");
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerifyEvidence = async (evidenceId: number) => {
    try {
      const check = await api.verifyEvidence(evidenceId);
      setNotice(
        check.status === "MATCH"
          ? `Integrity verified · ${shortHash(check.actual_sha256)}`
          : `HASH MISMATCH · expected ${shortHash(check.expected_sha256)}`,
      );
      await loadCase();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Verification failed");
    }
  };

  const handleReview = async (
    resultId: number,
    status: "VERIFIED_LEAD" | "DISMISSED",
  ) => {
    try {
      const updated = await api.review(resultId, status);
      setResults((curr) =>
        curr.map((r) => (r.id === updated.id ? updated : r)),
      );
      await loadCase();
      await refreshCases();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Review failed");
    }
  };

  const handleQuickIdentity = async (evidenceId: number) => {
    setQuickBusy(true);
    try {
      const resp = await api.analyze({
        evidence_id: evidenceId,
        modules: ["identity_match"],
      });
      setJobIds(resp.job_ids);
      setNotice("Queued 1:1 biometric verification job.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Biometric check failed");
    } finally {
      setQuickBusy(false);
    }
  };

  const handleQuickScene3D = async () => {
    const videoEv =
      selectedEvidence?.modality === "VIDEO"
        ? selectedEvidence
        : evidence.find((e) => e.modality === "VIDEO");
    if (!videoEv) return;
    setQuickBusy(true);
    try {
      const resp = await api.analyze({
        evidence_id: videoEv.id,
        modules: ["video_scan", "scene_3d"],
      });
      setJobIds(resp.job_ids);
      setNotice("Queued weapon scan & 3D scene reconstruction.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "3D scene job failed");
    } finally {
      setQuickBusy(false);
    }
  };

  const evidence = detail?.evidence ?? [];
  const selectedEvidence: Evidence | null = useMemo(
    () => evidence.find((e) => e.id === selectedEvidenceId) ?? evidence[0] ?? null,
    [evidence, selectedEvidenceId],
  );

  const canRunScene3D = Boolean(
    selectedEvidence?.modality === "VIDEO" ||
      evidence.some((e) => e.modality === "VIDEO"),
  );

  const smartDefaultSaveTitle = useMemo(() => {
    if (!detail) return "";
    const stamp = new Date().toLocaleString(undefined, {
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
    if (
      detail.case.title &&
      !detail.case.title.startsWith("Live Analysis —")
    ) {
      return detail.case.title;
    }
    const evName = selectedEvidence?.original_filename ?? "Forensic Run";
    return `${detail.case.case_number} - ${evName} (${stamp})`;
  }, [detail, selectedEvidence]);

  const handleSaveToHistory = async (newTitle: string) => {
    if (!detail) return;
    await api.updateCase(detail.case.id, { title: newTitle });
    markCaseSaved(detail.case.id, selectedEvidence?.modality);
    syncHistoryMeta();
    await loadCase();
    await refreshCases();
  };

  const handleDiscardFromHistory = () => {
    if (!detail) return;
    const nextMap = hideCaseFromHistory(detail.case.id);
    void nextMap;
    syncHistoryMeta();
    navigate("/cases");
  };

  const recentVisibleCases = useMemo(
    () =>
      cases.filter((c) => !historyMeta[String(c.id)]?.hidden).slice(0, 4),
    [cases, historyMeta],
  );

  return (
    <div className="flex min-h-full flex-col">
      {/* Section Stepper Quick-Jump Slideshow Bar */}
      <SectionStepper
        activeSection={activeSection}
        onSelectSection={jumpToSection}
      />

      <div className="mx-auto w-full max-w-[1380px] space-y-10 px-4 py-6 sm:px-6">
        {/* Global Feedback Banners */}
        {notice && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            className="rounded-xl border border-emerald-400/35 bg-emerald-500/10 px-4 py-2.5 font-mono text-xs text-emerald-200"
          >
            {notice}
          </motion.div>
        )}
        {error && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-xs text-red-200"
          >
            {error}
          </motion.div>
        )}

        {/* B. Model Initialization & 3D Animated Hero Overview Banner */}
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
        >
          <HeroOverview3D
            onStartAnalysis={() => jumpToSection("analysis")}
            activeCaseNumber={detail?.case.case_number}
          />
        </motion.div>

        <DisclaimerBanner compact />

        {/* Fresh Workspace Quick-Open Cases Row when no case selected */}
        {!id && !isNewMode && recentVisibleCases.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            className="space-y-2.5"
          >
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-2 label text-cyan-400">
                <FolderOpen className="h-3.5 w-3.5" />
                Recent Saved Investigations
              </span>
              <span className="font-mono text-[10.5px] text-slate-500">
                Or drop new evidence below to start a fresh case
              </span>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {recentVisibleCases.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => navigate(`/cases/${c.id}`)}
                  className="panel-glow p-3.5 text-left"
                >
                  <div className="flex items-center justify-between font-mono text-[10.5px]">
                    <span className="text-cyan-400">{c.case_number}</span>
                    <span className="text-slate-500">
                      {c.evidence_count} ev · {c.result_count} res
                    </span>
                  </div>
                  <p className="mt-1.5 line-clamp-1 text-sm font-semibold text-slate-100">
                    {c.title}
                  </p>
                  <p className="mt-1 font-mono text-[10px] text-slate-500">
                    {formatDate(c.created_at)}
                  </p>
                </button>
              ))}
            </div>
          </motion.div>
        )}

        {loading && id && (
          <div className="panel flex items-center gap-3 p-6 text-sm text-cyan-300">
            <Sparkles className="h-4 w-4 animate-spin" />
            Loading forensic case #{id}…
          </div>
        )}

        {/* C. Live Forensic Analysis Workspace */}
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.1 }}
          transition={{ duration: 0.4 }}
        >
          <EvidenceWorkspace
            caseId={id}
            evidence={evidence}
            results={results}
            selectedId={selectedEvidence?.id ?? null}
            onSelectEvidence={(item) => setSelectedEvidenceId(item.id)}
            onUploadFile={handleUploadFile}
            onIngestText={handleIngestText}
            onRunAnalysis={handleRunAnalysis}
            onVerifyEvidence={handleVerifyEvidence}
            uploading={uploading}
            submitting={submitting}
            polling={polling}
            jobs={jobs}
          />
        </motion.div>

        {/* D. Suspect & Database Verification Panel */}
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.1 }}
          transition={{ duration: 0.4 }}
        >
          <SuspectMatchCard
            evidence={evidence}
            results={results}
            selectedEvidence={selectedEvidence}
            onReview={handleReview}
            onRunIdentityCheck={handleQuickIdentity}
            busy={quickBusy || polling}
          />
        </motion.div>

        {/* E. Interactive 3D Crime Scene Reconstruction */}
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.1 }}
          transition={{ duration: 0.4 }}
        >
          <CrimeScene3D
            results={results}
            canRunScene3D={canRunScene3D}
            onRunScene3D={handleQuickScene3D}
            busy={quickBusy || polling}
          />
        </motion.div>

        {/* F. Forensic Analysis Report & One-Click PDF Export */}
        {detail ? (
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.1 }}
            transition={{ duration: 0.4 }}
          >
            <ForensicReport
              caseRecord={detail.case}
              evidence={evidence}
              results={results}
              timeline={timeline}
              audit={audit}
              onReview={handleReview}
            />
          </motion.div>
        ) : (
          <section id="section-report" className="panel p-8 text-center">
            <span className="label text-cyan-400">
              05 · Forensic Investigation Report
            </span>
            <h2 className="mt-1 text-lg font-bold text-slate-200">
              Report Standby
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              Upload evidence or select a saved case from the left sidebar to
              generate a formatted PDF forensic report.
            </p>
          </section>
        )}

        {/* G. Save-to-History Prompt Banner */}
        {detail && (evidence.length > 0 || results.length > 0) && (
          <SaveHistoryPrompt
            caseId={detail.case.id}
            defaultTitle={smartDefaultSaveTitle}
            alreadySaved={Boolean(historyMeta[String(detail.case.id)]?.saved)}
            onSaveCase={handleSaveToHistory}
            onDiscard={handleDiscardFromHistory}
          />
        )}

        {/* H. Integrated Forensic AI Assistant Chat (Inline + Floating Drawer) */}
        <ForensicChatDrawer
          caseId={id}
          caseNumber={detail?.case.case_number}
          messages={chatMessages}
          onMessagesChange={setChatMessages}
        />
      </div>
    </div>
  );
}
