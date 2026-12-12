export type Role = "ADMIN" | "EXAMINER";

/** Human-facing role label. The stored role stays EXAMINER for compatibility. */
export function roleLabel(role: Role): string {
  return role === "EXAMINER" ? "Builder" : role;
}
export type CaseStatus = "OPEN" | "UNDER_REVIEW" | "CLOSED";
export type Modality = "IMAGE" | "VIDEO" | "AUDIO" | "DNA" | "DOC";
export type JobStatus = "QUEUED" | "RUNNING" | "DONE" | "FAILED";
export type ReviewStatus = "PENDING_REVIEW" | "VERIFIED_LEAD" | "DISMISSED";

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface CaseSummary {
  id: number;
  case_number: string;
  title: string;
  summary: string | null;
  status: CaseStatus;
  lead_officer_id: number | null;
  lead_officer_name: string | null;
  created_at: string;
  closed_at: string | null;
  evidence_count: number;
  result_count: number;
  pending_reviews: number;
}

export interface Evidence {
  id: number;
  case_id: number;
  modality: Modality;
  original_filename: string;
  mime_type: string;
  file_size: number;
  sha256_hash: string;
  gps_lat: number | null;
  gps_lng: number | null;
  captured_at: string | null;
  uploaded_at: string;
  job_count: number;
}

export interface CaseDetail {
  case: CaseSummary;
  evidence: Evidence[];
}

export interface VerifyResult {
  evidence_id: number;
  expected_sha256: string;
  actual_sha256: string;
  status: "MATCH" | "MISMATCH";
  checked_at: string;
}

export interface Job {
  id: number;
  case_id: number;
  evidence_id: number;
  module_name: string;
  status: JobStatus;
  error: string | null;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  result_id: number | null;
}

export interface Artifact {
  name: string;
  kind: string;
  label: string;
  path: string;
}

export interface ModelInfo {
  name: string;
  provenance: string;
  version: string;
}

export interface ResultMetrics {
  model: ModelInfo;
  runtime: { device: string; latency_ms: number };
  inputs: Record<string, unknown>;
  outputs: Record<string, unknown> & {
    label?: string;
    confidence?: number | null;
    transcript?: string;
    segments?: { start: number; end: number; text: string }[];
    classes?: Record<string, number>;
    timeline?: { t: number; objects: { cls: string; conf: number }[] }[];
    flagged_frames?: { t: number; cls: string; conf: number }[];
    eye?: Record<string, number> | null;
    hair?: Record<string, number> | null;
    skin?: Record<string, number> | null;
    missing_loci?: string[];
    face_scores?: { index: number; fake: number; det_score: number }[];
    max_fake_score?: number | null;
    ela_mean?: number;
    ela_p95?: number;
    exif?: Record<string, string>;
    cosine?: number | null;
    thresholds?: Record<string, number>;
    synthetic_suspicion?: number;
    spectral?: Record<string, number>;
    language?: string;
    duration_s?: number;
    frames_sampled?: number;
    provenance_note?: string;
    profile_released?: boolean;
    profile?: {
      display_name?: string;
      details?: Record<string, unknown>;
      disclaimer?: string;
    } | null;
    analyses?: Record<
      string,
      { status?: string; score?: number | null; faces_detected?: number }
    >;
    summary?: string;
    brief?: string;
    captions?: { t: number; caption: string }[];
    objects?: { class: string; position_m: number[]; size_m: number[] }[];
    events?: Record<string, unknown>[];
    correlations?: Record<string, unknown>[];
    requested_language?: string | null;
    translation_to_english?: boolean;
    cue_counts?: Record<string, number>;
    peak_motion_score?: number;
  };
  limitations: string[];
  warnings: string[];
  artifacts: Artifact[];
}

export interface Result {
  id: number;
  job_id: number;
  case_id: number;
  evidence_id: number;
  module_name: string;
  prediction_label: string | null;
  confidence: number | null;
  review_status: ReviewStatus;
  reviewed_by: number | null;
  reviewed_at: string | null;
  created_at: string;
  metrics: ResultMetrics;
  artifacts: Artifact[];
}

export interface AuditEntry {
  id: number;
  user_id: number | null;
  user_name: string | null;
  case_id: number | null;
  action: string;
  entity_type: string | null;
  entity_id: number | null;
  details: Record<string, unknown> | null;
  timestamp: string;
}

export interface SystemModel {
  module: string;
  name: string;
  provenance: string;
  device: string;
  latency_ms: number | null;
  notes: string;
}

export interface ReportInfo {
  case_id: number;
  artifact_id: string;
  filename: string;
  sha256: string;
  generated_at: string;
  bytes: number;
}

export const MODULES_BY_MODALITY: Record<Modality, string[]> = {
  IMAGE: ["image_verify", "face_match", "identity_match", "scene_describe", "forensic_timeline", "evidence_fusion"],
  VIDEO: ["video_scan", "action_scan", "identity_match", "scene_describe", "scene_3d", "forensic_timeline", "evidence_fusion"],
  AUDIO: ["audio_scan", "identity_match", "forensic_timeline", "evidence_fusion"],
  DNA: ["genetic_screen", "forensic_timeline", "evidence_fusion"],
  DOC: ["text_scan", "forensic_timeline", "evidence_fusion"],
};

export const MODULE_LABELS: Record<string, string> = {
  image_verify: "Image verification",
  face_match: "Facial comparison",
  video_scan: "Object scan",
  action_scan: "Action and motion cues",
  audio_scan: "Audio screening",
  genetic_screen: "Genetic screen",
  identity_match: "Enrolled identity (demo)",
  scene_describe: "Scene description",
  scene_3d: "Coarse 3D layout",
  text_scan: "Pasted-text review",
  forensic_timeline: "Forensic timeline",
  evidence_fusion: "Multimodal fusion",
};

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ChatResponse {
  answer: string;
  model: string;
  provenance: string;
  sources: Record<string, unknown>[];
  disclaimer: string;
  latency_ms: number;
}

export interface TimelineResponse {
  events: {
    timestamp: string;
    evidence_id: number;
    filename: string;
    module: string;
    label: string | null;
    summary: string;
    sha256: string;
  }[];
  correlations: Record<string, unknown>[];
  disclaimer: string;
}

export interface CCTVFrameResponse {
  case_id: number;
  camera: string;
  frame_sha256: string;
  detections: { cls: string; conf: number; bbox: number[] }[];
  summary: string;
  disclaimer: string;
  latency_ms: number;
}

export interface CCTVFrameBatchResponse {
  case_id: number;
  camera: string;
  frames: CCTVFrameResponse[];
  disclaimer: string;
  total_latency_ms: number;
}

export interface DeploymentInfo {
  configured_workers: number;
  active_workers: number;
  queue_capacity: number;
  queue_depth: number;
  completed: number;
  failed: number;
  model_locks: Record<string, boolean>;
  mode: string;
  broker: string;
  database: string;
  worker_id: string;
  shared_vault: boolean;
  disclaimer: string;
}

export interface HealthOut {
  status: "ok" | "degraded";
  database: boolean;
  vault_writable: boolean;
  queue_depth: number;
  demo_mode: string;
  version: string;
}

export interface ModelWeightsStatus {
  [name: string]: {
    present: boolean;
    size_mb: number;
  };
}
