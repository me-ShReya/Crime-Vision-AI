import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  AudioWaveform,
  Camera,
  CheckCircle2,
  Cpu,
  FileText,
  Film,
  Image as ImageIcon,
  Layers,
  Loader2,
  Play,
  ScanLine,
  ShieldCheck,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { api, formatBytes, formatDate, shortHash } from "../api/client";
import type { CCTVFrameResponse, Evidence, Job, Result } from "../api/types";
import { MODULES_BY_MODALITY, MODULE_LABELS } from "../api/types";
import { useAuthedBlob } from "../hooks/useAuthedBlob";
import JobProgress from "./JobProgress";
import ModalityBadge from "./ModalityBadge";
import OverlaySlider from "./OverlaySlider";
import TiltCard from "./TiltCard";

interface EvidenceWorkspaceProps {
  caseId: number | null;
  evidence: Evidence[];
  results: Result[];
  selectedId: number | null;
  onSelectEvidence: (item: Evidence) => void;
  onUploadFile: (file: File) => Promise<void>;
  onIngestText: (title: string, text: string) => Promise<void>;
  onRunAnalysis: (
    evidenceId: number,
    modules: string[],
    pairEvidenceId: number | null,
  ) => Promise<void>;
  onVerifyEvidence: (evidenceId: number) => Promise<void>;
  uploading: boolean;
  submitting: boolean;
  polling: boolean;
  jobs: Job[];
}

const SCAN_STAGES = [
  "Extracting Frames / Audio Stream",
  "Running Biometric Match",
  "Scanning Weapons & Anomalies",
  "Generating 3D Scene Telemetry",
];

function AudioWaveformPlayer({ src }: { src: string }) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let raf = 0;
    let phase = 0;

    const draw = () => {
      const { width, height } = canvas;
      ctx.clearRect(0, 0, width, height);
      const bars = 56;
      const gap = 3;
      const barWidth = (width - gap * (bars - 1)) / bars;
      const audio = audioRef.current;
      const progress =
        audio && audio.duration > 0 ? audio.currentTime / audio.duration : 0;

      for (let i = 0; i < bars; i++) {
        const norm = i / bars;
        const baseAmp =
          0.22 +
          0.55 *
            Math.abs(Math.sin(i * 0.42 + (playing ? phase * 2.2 : 0.7))) *
            Math.abs(Math.cos(i * 0.17 - (playing ? phase : 0)));
        const h = Math.max(6, baseAmp * (height - 10));
        const x = i * (barWidth + gap);
        const y = (height - h) / 2;
        const active = norm <= progress;

        ctx.fillStyle = active
          ? "#10B981"
          : playing
            ? "rgba(6, 182, 212, 0.75)"
            : "rgba(6, 182, 212, 0.35)";
        ctx.beginPath();
        ctx.roundRect(x, y, barWidth, h, 3);
        ctx.fill();
      }

      if (playing) {
        phase += 0.06;
        raf = requestAnimationFrame(draw);
      }
    };

    draw();
    return () => cancelAnimationFrame(raf);
  }, [playing, src]);

  return (
    <div className="space-y-3 rounded-xl border border-emerald-400/20 bg-[#090D16]/85 p-4">
      <div className="flex items-center justify-between text-xs text-emerald-300">
        <span className="flex items-center gap-2 font-mono">
          <AudioWaveform className="h-4 w-4" />
          AUDIO SIGNAL MONITOR
        </span>
        <span className="font-mono text-[10.5px] text-slate-400">
          {playing ? "STREAMING" : "STANDBY"}
        </span>
      </div>
      <canvas
        ref={canvasRef}
        width={560}
        height={84}
        className="h-20 w-full rounded-lg bg-slate-950/60"
      />
      <audio
        ref={audioRef}
        src={src}
        controls
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        className="w-full"
      />
    </div>
  );
}

function MediaPreview({
  evidence,
  results,
  scanning,
}: {
  evidence: Evidence;
  results: Result[];
  scanning: boolean;
}) {
  const loader = useCallback(
    () => api.evidenceBlob(evidence.id),
    [evidence.id],
  );
  const { url, error } = useAuthedBlob(loader);

  const elaArtifact = useMemo(() => {
    for (const r of results) {
      if (r.evidence_id !== evidence.id) continue;
      const found = r.artifacts.find((a) => a.kind === "ela");
      if (found) return found;
    }
    return null;
  }, [results, evidence.id]);

  const elaLoader = useCallback(
    () =>
      elaArtifact
        ? api.artifactBlob(evidence.id, elaArtifact.name)
        : Promise.reject(new Error("none")),
    [evidence.id, elaArtifact],
  );
  const elaBlob = useAuthedBlob(elaArtifact ? elaLoader : null);

  const [showEla, setShowEla] = useState(false);
  const [stageIdx, setStageIdx] = useState(0);

  useEffect(() => {
    if (!scanning) {
      setStageIdx(0);
      return;
    }
    const timer = window.setInterval(() => {
      setStageIdx((prev) => (prev + 1) % SCAN_STAGES.length);
    }, 1800);
    return () => window.clearInterval(timer);
  }, [scanning]);

  return (
    <div className="relative overflow-hidden rounded-xl border border-slate-400/20 bg-[#090D16]/90">
      <div className="flex items-center justify-between border-b border-slate-400/15 px-3.5 py-2">
        <div className="flex items-center gap-2 truncate">
          <ModalityBadge modality={evidence.modality} />
          <span className="truncate font-mono text-xs text-slate-200">
            {evidence.original_filename}
          </span>
        </div>
        {elaArtifact && elaBlob.url && (
          <button
            type="button"
            onClick={() => setShowEla((v) => !v)}
            className={`rounded-md border px-2 py-0.5 font-mono text-[10.5px] transition ${
              showEla
                ? "border-cyan-400/60 bg-cyan-500/20 text-cyan-200"
                : "border-slate-400/20 bg-slate-800/60 text-slate-300 hover:border-cyan-400/40"
            }`}
          >
            {showEla ? "Hide ELA Overlay" : "Compare ELA Overlay"}
          </button>
        )}
      </div>

      <div className="relative min-h-[220px] p-3">
        {error && (
          <div className="flex h-48 items-center justify-center text-xs text-red-300">
            {error}
          </div>
        )}

        {!url && !error && (
          <div className="flex h-48 items-center justify-center gap-2 text-xs text-slate-400">
            <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
            Decrypting vault stream…
          </div>
        )}

        {url && evidence.modality === "IMAGE" && (
          <div className="overflow-hidden rounded-lg">
            {showEla && elaBlob.url ? (
              <OverlaySlider before={url} after={elaBlob.url} />
            ) : (
              <img
                src={url}
                alt={evidence.original_filename}
                className="mx-auto max-h-[340px] rounded-lg object-contain"
              />
            )}
          </div>
        )}

        {url && evidence.modality === "VIDEO" && (
          <video
            src={url}
            controls
            className="mx-auto max-h-[340px] w-full rounded-lg bg-black"
          />
        )}

        {url && evidence.modality === "AUDIO" && (
          <AudioWaveformPlayer src={url} />
        )}

        {url && (evidence.modality === "DOC" || evidence.modality === "DNA") && (
          <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-slate-400/15 bg-slate-900/60 p-6 text-center">
            <FileText className="h-8 w-8 text-cyan-300" />
            <p className="text-xs font-medium text-slate-200">
              {evidence.original_filename}
            </p>
            <p className="font-mono text-[11px] text-slate-400">
              {formatBytes(evidence.file_size)} · SHA-256{" "}
              {shortHash(evidence.sha256_hash)}
            </p>
          </div>
        )}

        {/* Animated Multi-Stage Forensic Scan Overlay */}
        <AnimatePresence>
          {scanning && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="pointer-events-none absolute inset-0 z-20 flex flex-col justify-between overflow-hidden rounded-lg bg-[#090D16]/65 backdrop-blur-[2px]"
            >
              {/* Laser sweep bar */}
              <div className="animate-scan-sweep h-16 w-full bg-gradient-to-b from-transparent via-cyan-400/35 to-transparent border-b-2 border-cyan-300 shadow-[0_0_24px_rgba(6,182,212,0.85)]" />

              <div className="m-3 rounded-xl border border-cyan-400/40 bg-[#0F172A]/95 p-3 shadow-cyan-glow">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 font-mono text-[11px] font-semibold text-cyan-300">
                    <ScanLine className="h-4 w-4 animate-pulse" />
                    FORENSIC PIPELINE ACTIVE
                  </span>
                  <span className="font-mono text-[10px] text-emerald-300">
                    STAGE {stageIdx + 1}/{SCAN_STAGES.length}
                  </span>
                </div>
                <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
                  {SCAN_STAGES.map((stage, i) => (
                    <div
                      key={stage}
                      className={`flex items-center gap-2 rounded-md px-2 py-1 font-mono text-[10.5px] ${
                        i === stageIdx
                          ? "bg-cyan-500/20 text-cyan-200"
                          : i < stageIdx
                            ? "text-emerald-300"
                            : "text-slate-500"
                      }`}
                    >
                      {i < stageIdx ? (
                        <CheckCircle2 className="h-3 w-3 shrink-0" />
                      ) : i === stageIdx ? (
                        <Loader2 className="h-3 w-3 shrink-0 animate-spin" />
                      ) : (
                        <span className="h-2 w-2 shrink-0 rounded-full bg-slate-600" />
                      )}
                      <span className="truncate">{stage}</span>
                    </div>
                  ))}
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

export default function EvidenceWorkspace({
  caseId,
  evidence,
  results,
  selectedId,
  onSelectEvidence,
  onUploadFile,
  onIngestText,
  onRunAnalysis,
  onVerifyEvidence,
  uploading,
  submitting,
  polling,
  jobs,
}: EvidenceWorkspaceProps) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [dragActive, setDragActive] = useState(false);
  const [modules, setModules] = useState<string[]>([]);
  const [pairId, setPairId] = useState<number | null>(null);

  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteTitle, setPasteTitle] = useState("Witness Statement / Log");
  const [pasteBody, setPasteBody] = useState("");
  const [pasting, setPasting] = useState(false);

  // Transient CCTV frame check
  const [cctvOpen, setCctvOpen] = useState(false);
  const [camera, setCamera] = useState("camera-01");
  const [frameBusy, setFrameBusy] = useState(false);
  const [frameResult, setFrameResult] = useState<CCTVFrameResponse | null>(null);
  const [frameError, setFrameError] = useState<string | null>(null);

  const selectedEvidence = useMemo(
    () => evidence.find((e) => e.id === selectedId) ?? evidence[0] ?? null,
    [evidence, selectedId],
  );

  // Sync default modules when selected evidence changes
  useEffect(() => {
    if (!selectedEvidence) {
      setModules([]);
      setPairId(null);
      return;
    }
    const allowed = MODULES_BY_MODALITY[selectedEvidence.modality];
    // Include identity_match & scene_3d automatically where supported for seamless workflow
    setModules(allowed.filter((m) => m !== "face_match"));
    setPairId(null);
  }, [selectedEvidence?.id, selectedEvidence?.modality]);

  const allowedModules = selectedEvidence
    ? MODULES_BY_MODALITY[selectedEvidence.modality]
    : [];
  const imageEvidence = evidence.filter((item) => item.modality === "IMAGE");

  const handleDrop = (event: React.DragEvent) => {
    event.preventDefault();
    setDragActive(false);
    const file = event.dataTransfer.files?.[0];
    if (file) void onUploadFile(file);
  };

  const handlePasteSubmit = async () => {
    if (!pasteTitle.trim() || !pasteBody.trim()) return;
    setPasting(true);
    try {
      await onIngestText(pasteTitle.trim(), pasteBody);
      setPasteBody("");
      setPasteOpen(false);
    } finally {
      setPasting(false);
    }
  };

  const analyseCctvFrame = async (file: File | undefined) => {
    if (!file || !caseId || frameBusy) return;
    setFrameBusy(true);
    setFrameError(null);
    try {
      const frame = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
          const val = String(reader.result ?? "");
          resolve(val.slice(val.indexOf(",") + 1));
        };
        reader.onerror = () => reject(new Error("Could not read frame"));
        reader.readAsDataURL(file);
      });
      setFrameResult(
        await api.cctvFrame({
          case_id: caseId,
          frame,
          camera: camera.trim() || "camera-01",
        }),
      );
    } catch (err) {
      setFrameError(err instanceof Error ? err.message : "Frame check failed");
    } finally {
      setFrameBusy(false);
    }
  };

  const scanning = uploading || submitting || polling;

  return (
    <section id="section-analysis" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <span className="label text-cyan-400">02 · Live Evidence Ingestion</span>
          <h2 className="mt-1 text-xl font-bold text-slate-100">
            Live Forensic Analysis Workspace
          </h2>
          <p className="text-xs text-slate-400">
            Upload CCTV video, photographs, or audio recordings. Originals are
            SHA-256 hashed on ingest before running multi-stage AI screening.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setPasteOpen((v) => !v)}
            className="btn-ghost !py-1.5 !text-xs"
          >
            <FileText className="h-3.5 w-3.5 text-cyan-300" />
            {pasteOpen ? "Close Text Note" : "+ Paste Text / Log"}
          </button>
          {caseId && (
            <button
              type="button"
              onClick={() => setCctvOpen((v) => !v)}
              className="btn-ghost !py-1.5 !text-xs"
            >
              <Camera className="h-3.5 w-3.5 text-emerald-300" />
              {cctvOpen ? "Hide CCTV Check" : "Transient CCTV Check"}
            </button>
          )}
        </div>
      </div>

      {/* Paste Text Drawer */}
      <AnimatePresence>
        {pasteOpen && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="overflow-hidden"
          >
            <div className="panel space-y-3 p-4">
              <div className="flex items-center justify-between">
                <span className="label text-cyan-300">
                  Ingest Immutable DOC Note
                </span>
                <span className="font-mono text-[10.5px] text-slate-500">
                  SHA-256 stamped on vault entry
                </span>
              </div>
              <input
                className="input"
                value={pasteTitle}
                onChange={(e) => setPasteTitle(e.target.value)}
                placeholder="Note title"
              />
              <textarea
                className="input min-h-[100px] font-mono text-xs"
                value={pasteBody}
                onChange={(e) => setPasteBody(e.target.value)}
                placeholder="Paste witness statement, dispatch log, or forensic note…"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setPasteOpen(false)}
                  className="btn-ghost !py-1.5 !text-xs"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={pasting || !pasteBody.trim()}
                  onClick={() => void handlePasteSubmit()}
                  className="btn-primary !py-1.5 !text-xs"
                >
                  {pasting ? "Ingesting…" : "Ingest Note"}
                </button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Transient CCTV Drawer */}
      <AnimatePresence>
        {cctvOpen && caseId && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="overflow-hidden"
          >
            <div className="panel grid gap-4 p-4 sm:grid-cols-2">
              <div className="space-y-2">
                <span className="label text-emerald-300">
                  Transient CCTV Frame Check (In-Memory)
                </span>
                <input
                  className="input"
                  value={camera}
                  onChange={(e) => setCamera(e.target.value)}
                  placeholder="Camera ID (e.g. cam-west-02)"
                />
                <input
                  type="file"
                  accept="image/jpeg,image/png"
                  className="input text-xs"
                  onChange={(e) => void analyseCctvFrame(e.target.files?.[0])}
                />
                <p className="text-[11px] text-slate-400">
                  {frameBusy
                    ? "Running transient YOLO detection…"
                    : "Analysed in memory; only derived detections and SHA-256 are logged."}
                </p>
              </div>
              <div className="rounded-xl border border-slate-400/15 bg-[#090D16]/75 p-3 text-xs">
                {frameError && <p className="text-red-300">{frameError}</p>}
                {!frameResult && !frameError && (
                  <p className="text-slate-500">
                    Select a JPEG/PNG frame to run transient person &amp; vehicle
                    detection.
                  </p>
                )}
                {frameResult && (
                  <div className="space-y-1.5">
                    <p className="font-mono text-[10.5px] text-cyan-300">
                      SHA-256 {shortHash(frameResult.frame_sha256)}
                    </p>
                    <p className="font-medium text-slate-100">
                      {frameResult.summary}
                    </p>
                    <p className="font-mono text-[11px] text-slate-400">
                      {frameResult.detections.length} detection(s) ·{" "}
                      {frameResult.latency_ms} ms
                    </p>
                    <p className="text-[10.5px] text-amber-300">
                      {frameResult.disclaimer}
                    </p>
                  </div>
                )}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Main Split Workspace */}
      <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
        {/* Left Column: Drag-Drop Zone + Live Media Preview */}
        <div className="space-y-4">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
            onClick={() => fileInput.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                fileInput.current?.click();
              }
            }}
            className={`group relative cursor-pointer overflow-hidden rounded-2xl border-2 border-dashed p-6 text-center transition-all ${
              dragActive
                ? "border-cyan-400 bg-cyan-500/15 shadow-cyan-glow"
                : "border-slate-400/25 bg-[#1E293B]/45 hover:border-cyan-400/50 hover:bg-[#1E293B]/70"
            }`}
          >
            <input
              ref={fileInput}
              type="file"
              accept=".mp4,.avi,.mov,.jpg,.jpeg,.png,.webp,.wav,.mp3,.m4a,.ogg,.csv,.txt"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void onUploadFile(file);
                e.target.value = "";
              }}
            />

            <div className="mx-auto mb-3 grid h-12 w-12 place-items-center rounded-2xl border border-cyan-400/35 bg-cyan-500/10 text-cyan-300 transition group-hover:scale-105">
              {uploading ? (
                <Loader2 className="h-6 w-6 animate-spin" />
              ) : (
                <UploadCloud className="h-6 w-6" />
              )}
            </div>

            <p className="text-sm font-semibold text-slate-100">
              {uploading
                ? "Ingesting & Computing SHA-256 Custody Hash…"
                : "Drop Crime Scene Evidence Here or Browse"}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              Supports Video (<span className="font-mono text-cyan-300">.mp4, .avi, .mov</span>), Image (
              <span className="font-mono text-cyan-300">.jpg, .png, .webp</span>), and Audio (
              <span className="font-mono text-emerald-300">.wav, .mp3, .m4a</span>)
            </p>

            <div className="mt-3 flex flex-wrap justify-center gap-2 font-mono text-[10px] text-slate-400">
              <span className="inline-flex items-center gap-1 rounded-full border border-slate-400/15 bg-[#090D16]/70 px-2.5 py-0.5">
                <Film className="h-3 w-3 text-violet-300" /> CCTV / Video
              </span>
              <span className="inline-flex items-center gap-1 rounded-full border border-slate-400/15 bg-[#090D16]/70 px-2.5 py-0.5">
                <ImageIcon className="h-3 w-3 text-cyan-300" /> Scene / Portrait
              </span>
              <span className="inline-flex items-center gap-1 rounded-full border border-slate-400/15 bg-[#090D16]/70 px-2.5 py-0.5">
                <AudioWaveform className="h-3 w-3 text-emerald-300" /> Voice / Call
              </span>
            </div>
          </div>

          {/* Live Media Preview Player */}
          {selectedEvidence ? (
            <MediaPreview
              evidence={selectedEvidence}
              results={results}
              scanning={scanning}
            />
          ) : (
            <div className="panel flex h-52 flex-col items-center justify-center gap-2 p-6 text-center">
              <Sparkles className="h-6 w-6 text-cyan-400/70" />
              <p className="text-sm font-medium text-slate-300">
                No Evidence Selected Yet
              </p>
              <p className="max-w-sm text-xs text-slate-500">
                Drop an image, CCTV clip, or audio recording above to launch an
                automated investigation or select an item from the custody register.
              </p>
            </div>
          )}
        </div>

        {/* Right Column: Evidence Custody List + Pipeline Execution */}
        <div className="space-y-4">
          {/* Pipeline Trigger Card */}
          <TiltCard intensity={4} className="panel-glow p-4">
            <div className="flex items-center justify-between border-b border-slate-400/15 pb-3">
              <div>
                <span className="label text-cyan-400">AI Screening Pipeline</span>
                <h3 className="text-sm font-semibold text-slate-100">
                  {selectedEvidence
                    ? selectedEvidence.original_filename
                    : "Awaiting Evidence"}
                </h3>
              </div>
              {selectedEvidence && (
                <span className="font-mono text-[11px] text-slate-400">
                  #{selectedEvidence.id}
                </span>
              )}
            </div>

            {selectedEvidence ? (
              <div className="mt-3 space-y-3">
                <div className="grid gap-1.5 sm:grid-cols-2">
                  {allowedModules.map((mod) => {
                    const checked = modules.includes(mod);
                    return (
                      <label
                        key={mod}
                        className={`flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-2 text-xs transition ${
                          checked
                            ? "border-cyan-400/45 bg-cyan-500/10 text-cyan-100"
                            : "border-slate-400/15 bg-[#090D16]/50 text-slate-300 hover:border-slate-400/35"
                        }`}
                      >
                        <input
                          type="checkbox"
                          className="accent-[#06B6D4]"
                          checked={checked}
                          onChange={(e) =>
                            setModules((curr) =>
                              e.target.checked
                                ? [...curr, mod]
                                : curr.filter((m) => m !== mod),
                            )
                          }
                        />
                        <span className="truncate">
                          {MODULE_LABELS[mod] ?? mod}
                        </span>
                      </label>
                    );
                  })}
                </div>

                {modules.includes("face_match") && (
                  <div className="rounded-lg border border-slate-400/15 bg-[#090D16]/60 p-2.5">
                    <label className="label mb-1 block" htmlFor="pair-select">
                      1:1 Facial Comparison Target
                    </label>
                    <select
                      id="pair-select"
                      className="input !py-1.5 !text-xs"
                      value={pairId ?? ""}
                      onChange={(e) =>
                        setPairId(e.target.value ? Number(e.target.value) : null)
                      }
                    >
                      <option value="">Select comparison image…</option>
                      {imageEvidence
                        .filter((img) => img.id !== selectedEvidence.id)
                        .map((img) => (
                          <option key={img.id} value={img.id}>
                            #{img.id} · {img.original_filename}
                          </option>
                        ))}
                    </select>
                  </div>
                )}

                <motion.button
                  whileHover={{ scale: 1.01 }}
                  whileTap={{ scale: 0.99 }}
                  type="button"
                  disabled={
                    submitting ||
                    polling ||
                    !modules.length ||
                    (modules.includes("face_match") && !pairId)
                  }
                  onClick={() =>
                    void onRunAnalysis(selectedEvidence.id, modules, pairId)
                  }
                  className="btn-primary w-full py-2.5 text-sm shadow-cyan-glow"
                >
                  {submitting || polling ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Analyzing Evidence ({jobs.filter((j) => j.status === "DONE").length}/
                      {jobs.length || modules.length})…
                    </>
                  ) : (
                    <>
                      <Play className="h-4 w-4 fill-current" />
                      Analyze Evidence ({modules.length} module
                      {modules.length === 1 ? "" : "s"})
                    </>
                  )}
                </motion.button>

                {jobs.length > 0 && (
                  <div className="space-y-2 rounded-xl border border-slate-400/15 bg-[#090D16]/70 p-3">
                    <div className="flex items-center justify-between font-mono text-[10.5px] text-slate-400">
                      <span className="flex items-center gap-1.5 text-cyan-300">
                        <Cpu className="h-3.5 w-3.5" /> CPU Worker Telemetry
                      </span>
                      {polling && <span>10–40s / module</span>}
                    </div>
                    <JobProgress jobs={jobs} />
                  </div>
                )}
              </div>
            ) : (
              <p className="mt-3 text-xs text-slate-500">
                Upload or select an evidence artifact to configure AI analysis
                pipelines.
              </p>
            )}
          </TiltCard>

          {/* Evidence Register List */}
          <div className="panel overflow-hidden">
            <div className="panel-head">
              <span className="flex items-center gap-2 label">
                <Layers className="h-3.5 w-3.5 text-cyan-400" />
                Evidence Custody Register ({evidence.length})
              </span>
            </div>
            <div className="max-h-[260px] divide-y divide-slate-400/10 overflow-y-auto">
              {evidence.map((item) => {
                const active = selectedEvidence?.id === item.id;
                return (
                  <div
                    key={item.id}
                    onClick={() => onSelectEvidence(item)}
                    className={`flex cursor-pointer items-center justify-between gap-3 px-4 py-2.5 transition ${
                      active
                        ? "bg-cyan-500/10"
                        : "hover:bg-slate-800/40"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <ModalityBadge modality={item.modality} />
                        <span className="truncate text-xs font-medium text-slate-100">
                          {item.original_filename}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[10px] text-slate-500">
                        <span>{formatBytes(item.file_size)}</span>
                        <span>·</span>
                        <span>{shortHash(item.sha256_hash)}</span>
                        <span>·</span>
                        <span>{formatDate(item.uploaded_at)}</span>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void onVerifyEvidence(item.id);
                      }}
                      className="inline-flex shrink-0 items-center gap-1 rounded-md border border-emerald-400/30 bg-emerald-500/10 px-2 py-1 font-mono text-[10.5px] text-emerald-300 transition hover:bg-emerald-500/20"
                    >
                      <ShieldCheck className="h-3 w-3" />
                      Verify
                    </button>
                  </div>
                );
              })}
              {!evidence.length && (
                <p className="px-4 py-8 text-center text-xs text-slate-500">
                  No evidence registered in this case yet.
                </p>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
