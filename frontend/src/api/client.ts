import type {
  AuditEntry,
  CaseDetail,
  CaseSummary,
  Evidence,
  Job,
  ReportInfo,
  Result,
  SystemModel,
  TokenResponse,
  User,
  VerifyResult,
} from "./types";

const TOKEN_KEY = "cv_token";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function parseError(response: Response): Promise<ApiError> {
  let detail = `${response.status} ${response.statusText}`;
  try {
    const payload = await response.json();
    if (typeof payload?.detail === "string") detail = payload.detail;
    else if (Array.isArray(payload?.detail)) {
      detail = payload.detail
        .map((item: { msg?: string; loc?: string[] }) => item.msg ?? "invalid input")
        .join("; ");
    }
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(response.status, detail);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`/api${path}`, { ...init, headers });
  if (response.status === 401) {
    setToken(null);
    throw new ApiError(401, "Session expired");
  }
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

async function requestBlob(path: string): Promise<Blob> {
  const headers = new Headers();
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`/api${path}`, { headers });
  if (!response.ok) throw await parseError(response);
  return await response.blob();
}

export const api = {
  login: (email: string, password: string) =>
    request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  me: () => request<User>("/auth/me"),

  listCases: () => request<CaseSummary[]>("/cases"),

  createCase: (payload: { title: string; summary?: string }) =>
    request<CaseSummary>("/cases", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getCase: (id: number) => request<CaseDetail>(`/cases/${id}`),

  updateCase: (id: number, payload: Record<string, unknown>) =>
    request<CaseSummary>(`/cases/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  uploadEvidence: (caseId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Evidence>(`/cases/${caseId}/evidence`, {
      method: "POST",
      body: form,
    });
  },

  verifyEvidence: (evidenceId: number) =>
    request<VerifyResult>(`/evidence/${evidenceId}/verify`),

  analyze: (payload: {
    evidence_id: number;
    modules: string[];
    pair_evidence_id?: number | null;
  }) =>
    request<{ job_ids: number[] }>("/analyze", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  job: (id: number) => request<Job>(`/jobs/${id}`),

  results: (caseId: number) => request<Result[]>(`/cases/${caseId}/results`),

  review: (resultId: number, status: "VERIFIED_LEAD" | "DISMISSED") =>
    request<Result>(`/results/${resultId}/review`, {
      method: "PATCH",
      body: JSON.stringify({ review_status: status }),
    }),

  audit: (caseId: number) => request<AuditEntry[]>(`/cases/${caseId}/audit`),

  generateReport: (caseId: number) =>
    request<ReportInfo>(`/cases/${caseId}/report`, { method: "POST" }),

  models: () => request<SystemModel[]>("/system/models"),

  evidenceBlob: (evidenceId: number) => requestBlob(`/evidence/${evidenceId}/file`),

  artifactBlob: (evidenceId: number, name: string) =>
    requestBlob(`/evidence/${evidenceId}/artifacts/${encodeURIComponent(name)}`),

  reportBlob: (caseId: number, artifactId: string) =>
    requestBlob(`/cases/${caseId}/report/${encodeURIComponent(artifactId)}`),
};

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function shortHash(hash: string): string {
  return `${hash.slice(0, 12)}…${hash.slice(-8)}`;
}
