import { useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  FileText,
  Film,
  Image as ImageIcon,
  MoreVertical,
  Pencil,
  Plus,
  Search,
  ShieldAlert,
  Trash2,
  Volume2,
  X,
  Dna,
} from "lucide-react";
import { formatDate } from "../api/client";
import type { CaseSummary, Modality } from "../api/types";
import { inferCaseModality, type CaseHistoryMeta } from "../utils/caseHistory";

interface SidebarHistoryProps {
  cases: CaseSummary[];
  historyMeta: Record<string, CaseHistoryMeta>;
  activeCaseId: number | null;
  open: boolean;
  loading?: boolean;
  onToggle: () => void;
  onNewCase: () => void;
  onSelectCase: (caseId: number) => void;
  onRenameCase: (caseId: number, newTitle: string) => Promise<void>;
  onDeleteCase: (caseId: number) => void;
}

const MODALITY_CHIP: Record<
  Modality,
  { label: string; icon: typeof Film; cls: string }
> = {
  VIDEO: {
    label: "Video",
    icon: Film,
    cls: "border-violet-400/35 bg-violet-500/10 text-violet-300",
  },
  IMAGE: {
    label: "Image",
    icon: ImageIcon,
    cls: "border-cyan-400/35 bg-cyan-500/10 text-cyan-300",
  },
  AUDIO: {
    label: "Audio",
    icon: Volume2,
    cls: "border-emerald-400/35 bg-emerald-500/10 text-emerald-300",
  },
  DNA: {
    label: "DNA",
    icon: Dna,
    cls: "border-rose-400/35 bg-rose-500/10 text-rose-300",
  },
  DOC: {
    label: "Doc",
    icon: FileText,
    cls: "border-slate-400/30 bg-slate-500/10 text-slate-300",
  },
};

export default function SidebarHistory({
  cases,
  historyMeta,
  activeCaseId,
  open,
  loading = false,
  onToggle,
  onNewCase,
  onSelectCase,
  onRenameCase,
  onDeleteCase,
}: SidebarHistoryProps) {
  const [query, setQuery] = useState("");
  const [menuOpenId, setMenuOpenId] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [savingId, setSavingId] = useState<number | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<CaseSummary | null>(null);
  const [renameError, setRenameError] = useState<string | null>(null);

  const visibleCases = useMemo(() => {
    const q = query.trim().toLowerCase();
    return cases.filter((c) => {
      const meta = historyMeta[String(c.id)];
      if (meta?.hidden) return false;
      if (!q) return true;
      return (
        c.title.toLowerCase().includes(q) ||
        c.case_number.toLowerCase().includes(q)
      );
    });
  }, [cases, historyMeta, query]);

  const startRename = (c: CaseSummary) => {
    setMenuOpenId(null);
    setEditingId(c.id);
    setEditTitle(c.title);
    setRenameError(null);
  };

  const commitRename = async (caseId: number) => {
    const trimmed = editTitle.trim();
    if (trimmed.length < 3) {
      setRenameError("Title must be at least 3 characters.");
      return;
    }
    setSavingId(caseId);
    setRenameError(null);
    try {
      await onRenameCase(caseId, trimmed);
      setEditingId(null);
    } catch (err) {
      setRenameError(err instanceof Error ? err.message : "Rename failed");
    } finally {
      setSavingId(null);
    }
  };

  return (
    <>
      {/* Collapsed floating reopen trigger */}
      <AnimatePresence>
        {!open && (
          <motion.button
            initial={{ opacity: 0, x: -16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -16 }}
            transition={{ duration: 0.2 }}
            onClick={onToggle}
            title="Expand Forensic Case History"
            className="fixed left-3 top-20 z-30 flex items-center gap-1.5 rounded-xl border border-cyan-400/30 bg-[#0F172A]/90 px-2.5 py-2 text-xs font-medium text-cyan-300 shadow-lg shadow-black/50 backdrop-blur-md transition hover:border-cyan-400/60 hover:bg-[#1E293B]"
          >
            <ChevronRight className="h-4 w-4" />
            <span className="hidden sm:inline">Case History</span>
          </motion.button>
        )}
      </AnimatePresence>

      {/* Mobile backdrop */}
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onToggle}
            className="fixed inset-0 z-30 bg-black/60 backdrop-blur-sm lg:hidden"
          />
        )}
      </AnimatePresence>

      {/* Collapsible Gemini-Style Case History Sidebar */}
      <AnimatePresence initial={false}>
        {open && (
          <motion.aside
            key="forensic-sidebar"
            initial={{ width: 0, opacity: 0, x: -24 }}
            animate={{ width: 300, opacity: 1, x: 0 }}
            exit={{ width: 0, opacity: 0, x: -24 }}
            transition={{ type: "spring", stiffness: 320, damping: 32 }}
            className="fixed bottom-0 left-0 top-[57px] z-40 flex shrink-0 flex-col overflow-hidden border-r border-slate-400/15 bg-[#0B111E]/95 backdrop-blur-xl lg:sticky lg:top-[57px] lg:h-[calc(100vh-57px)]"
          >
            <div className="flex w-[300px] flex-1 flex-col overflow-hidden">
              {/* Top Action Header */}
              <div className="space-y-3 border-b border-slate-400/15 p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.16em] text-cyan-400/90">
                    Case Dossiers
                  </span>
                  <button
                    onClick={onToggle}
                    title="Collapse sidebar"
                    className="rounded-lg border border-slate-400/15 bg-slate-800/50 p-1 text-slate-400 transition hover:border-cyan-400/40 hover:text-cyan-300"
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                </div>

                <motion.button
                  whileHover={{ scale: 1.015 }}
                  whileTap={{ scale: 0.985 }}
                  onClick={onNewCase}
                  className="flex w-full items-center justify-center gap-2 rounded-xl border border-cyan-400/40 bg-gradient-to-r from-cyan-500/20 via-cyan-400/15 to-emerald-500/15 px-3.5 py-2.5 text-sm font-semibold text-cyan-100 shadow-cyan-glow transition hover:border-cyan-300/70 hover:from-cyan-500/30 hover:to-emerald-500/25"
                >
                  <Plus className="h-4 w-4 text-cyan-300" />
                  New Forensic Case
                </motion.button>

                {/* Filter input */}
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
                  <input
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Filter case history…"
                    className="w-full rounded-lg border border-slate-400/15 bg-[#090D16]/80 py-1.5 pl-8 pr-3 text-xs text-slate-200 placeholder:text-slate-500 focus:border-cyan-400/50 focus:outline-none"
                  />
                </div>
              </div>

              {/* Saved Case List */}
              <div className="flex-1 space-y-1.5 overflow-y-auto p-2.5">
                {loading && !visibleCases.length && (
                  <div className="space-y-2 p-2">
                    {[1, 2, 3].map((k) => (
                      <div
                        key={k}
                        className="h-16 animate-pulse rounded-xl bg-slate-800/40"
                      />
                    ))}
                  </div>
                )}

                {!loading && visibleCases.length === 0 && (
                  <div className="rounded-xl border border-dashed border-slate-400/15 px-3 py-6 text-center text-xs text-slate-500">
                    No saved forensic cases match your filter.
                  </div>
                )}

                {visibleCases.map((item) => {
                  const active = item.id === activeCaseId;
                  const meta = historyMeta[String(item.id)];
                  const modality = inferCaseModality(item.title, meta);
                  const chip = modality ? MODALITY_CHIP[modality] : null;
                  const ModalityIcon = chip?.icon;
                  const isEditing = editingId === item.id;

                  return (
                    <motion.div
                      key={item.id}
                      layout
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      className={`group relative rounded-xl border p-2.5 transition-all ${
                        active
                          ? "border-cyan-400/50 bg-cyan-500/10 shadow-[0_0_20px_rgba(6,182,212,0.12)]"
                          : "border-slate-400/10 bg-[#1E293B]/35 hover:border-slate-400/30 hover:bg-[#1E293B]/65"
                      }`}
                    >
                      {isEditing ? (
                        <div className="space-y-1.5">
                          <input
                            autoFocus
                            value={editTitle}
                            onChange={(e) => setEditTitle(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") void commitRename(item.id);
                              if (e.key === "Escape") {
                                setEditingId(null);
                                setRenameError(null);
                              }
                            }}
                            className="w-full rounded-md border border-cyan-400/50 bg-[#090D16] px-2 py-1 text-xs text-slate-100 focus:outline-none"
                          />
                          {renameError && (
                            <p className="text-[10.5px] text-red-300">
                              {renameError}
                            </p>
                          )}
                          <div className="flex items-center justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingId(null);
                                setRenameError(null);
                              }}
                              className="rounded px-2 py-0.5 text-[11px] text-slate-400 hover:bg-slate-800"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              disabled={savingId === item.id}
                              onClick={() => void commitRename(item.id)}
                              className="inline-flex items-center gap-1 rounded bg-cyan-500/20 px-2 py-0.5 text-[11px] font-medium text-cyan-200 hover:bg-cyan-500/30"
                            >
                              <Check className="h-3 w-3" />
                              Save
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div
                          role="button"
                          tabIndex={0}
                          onClick={() => {
                            setMenuOpenId(null);
                            onSelectCase(item.id);
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              onSelectCase(item.id);
                            }
                          }}
                          className="cursor-pointer pr-6"
                        >
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono text-[10px] text-cyan-400">
                              {item.case_number}
                            </span>
                            {chip && ModalityIcon && (
                              <span
                                className={`inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 font-mono text-[9.5px] ${chip.cls}`}
                              >
                                <ModalityIcon className="h-2.5 w-2.5" />
                                {chip.label}
                              </span>
                            )}
                          </div>
                          <p className="mt-1 line-clamp-2 text-[12.5px] font-medium leading-snug text-slate-100">
                            {item.title}
                          </p>
                          <div className="mt-1.5 flex items-center justify-between font-mono text-[10px] text-slate-500">
                            <span>{formatDate(item.created_at)}</span>
                            <span>
                              {item.evidence_count} ev · {item.result_count} res
                            </span>
                          </div>
                        </div>
                      )}

                      {/* Three-dot context menu */}
                      {!isEditing && (
                        <div className="absolute right-2 top-2">
                          <button
                            type="button"
                            aria-label="Case options"
                            onClick={(e) => {
                              e.stopPropagation();
                              setMenuOpenId((prev) =>
                                prev === item.id ? null : item.id,
                              );
                            }}
                            className="rounded-md p-1 text-slate-400 opacity-75 transition hover:bg-slate-700/60 hover:text-slate-100 group-hover:opacity-100"
                          >
                            <MoreVertical className="h-3.5 w-3.5" />
                          </button>

                          <AnimatePresence>
                            {menuOpenId === item.id && (
                              <motion.div
                                initial={{ opacity: 0, scale: 0.95, y: -4 }}
                                animate={{ opacity: 1, scale: 1, y: 0 }}
                                exit={{ opacity: 0, scale: 0.95, y: -4 }}
                                transition={{ duration: 0.14 }}
                                onClick={(e) => e.stopPropagation()}
                                className="absolute right-0 top-7 z-50 w-36 overflow-hidden rounded-lg border border-slate-400/20 bg-[#0F172A] py-1 shadow-2xl"
                              >
                                <button
                                  type="button"
                                  onClick={() => startRename(item)}
                                  className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs text-slate-200 hover:bg-cyan-500/15 hover:text-cyan-200"
                                >
                                  <Pencil className="h-3.5 w-3.5" />
                                  Rename Case
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setMenuOpenId(null);
                                    setConfirmDelete(item);
                                  }}
                                  className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs text-red-300 hover:bg-red-500/15"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                  Delete Case
                                </button>
                              </motion.div>
                            )}
                          </AnimatePresence>
                        </div>
                      )}
                    </motion.div>
                  );
                })}
              </div>

              {/* Footer note */}
              <div className="border-t border-slate-400/15 px-3.5 py-2.5 font-mono text-[10px] text-slate-500">
                {visibleCases.length} dossier{visibleCases.length === 1 ? "" : "s"} in history
              </div>
            </div>
          </motion.aside>
        )}
      </AnimatePresence>

      {/* Delete Confirmation Modal */}
      <AnimatePresence>
        {confirmDelete && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
            onClick={() => setConfirmDelete(null)}
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.94, y: 12 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.94, y: 12 }}
              onClick={(e) => e.stopPropagation()}
              className="w-full max-w-md rounded-2xl border border-red-500/35 bg-[#0F172A] p-5 shadow-2xl shadow-red-950/40"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="grid h-9 w-9 place-items-center rounded-xl border border-red-500/40 bg-red-500/15 text-red-400">
                    <ShieldAlert className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-slate-100">
                      Remove Case from History?
                    </h3>
                    <p className="font-mono text-[11px] text-slate-400">
                      {confirmDelete.case_number}
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => setConfirmDelete(null)}
                  className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <p className="mt-3 text-xs leading-relaxed text-slate-300">
                You are about to remove{" "}
                <span className="font-semibold text-slate-100">
                  “{confirmDelete.title}”
                </span>{" "}
                from your saved Forensic Case History sidebar. Underlying
                immutable vault custody records remain protected on the server.
              </p>

              <div className="mt-5 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setConfirmDelete(null)}
                  className="btn-ghost !py-1.5 !text-xs"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onDeleteCase(confirmDelete.id);
                    setConfirmDelete(null);
                  }}
                  className="btn-danger !py-1.5 !text-xs"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Delete from History
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
