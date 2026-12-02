import type { Modality } from "../api/types";

const HISTORY_STORAGE_KEY = "cv_case_history_v1";

export interface CaseHistoryMeta {
  caseId: number;
  saved?: boolean;
  hidden?: boolean;
  primaryModality?: Modality;
  savedAt?: string;
}

type HistoryMap = Record<string, CaseHistoryMeta>;

export function readHistoryMap(): HistoryMap {
  try {
    const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return typeof parsed === "object" && parsed !== null ? parsed : {};
  } catch {
    return {};
  }
}

export function writeHistoryMap(map: HistoryMap): void {
  try {
    localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(map));
  } catch {
    /* ignore quota errors */
  }
}

export function upsertCaseHistoryMeta(
  caseId: number,
  patch: Partial<CaseHistoryMeta>,
): HistoryMap {
  const map = readHistoryMap();
  const key = String(caseId);
  map[key] = {
    ...(map[key] ?? { caseId }),
    ...patch,
    caseId,
  };
  writeHistoryMap(map);
  return map;
}

export function hideCaseFromHistory(caseId: number): HistoryMap {
  return upsertCaseHistoryMeta(caseId, { hidden: true, saved: false });
}

export function markCaseSaved(caseId: number, primaryModality?: Modality): HistoryMap {
  return upsertCaseHistoryMeta(caseId, {
    saved: true,
    hidden: false,
    primaryModality,
    savedAt: new Date().toISOString(),
  });
}

export function inferCaseModality(
  title: string,
  meta?: CaseHistoryMeta,
): Modality | null {
  if (meta?.primaryModality) return meta.primaryModality;
  const lower = title.toLowerCase();
  if (/\b(cctv|video|mp4|mov|footage|cam|surveillance)\b/.test(lower)) return "VIDEO";
  if (/\b(audio|voice|wav|mp3|call|recording|speech)\b/.test(lower)) return "AUDIO";
  if (/\b(dna|genetic|genotype|snp)\b/.test(lower)) return "DNA";
  if (/\b(note|text|doc|log|transcript)\b/.test(lower)) return "DOC";
  if (/\b(image|photo|portrait|face|frame|atm|img)\b/.test(lower)) return "IMAGE";
  return null;
}
