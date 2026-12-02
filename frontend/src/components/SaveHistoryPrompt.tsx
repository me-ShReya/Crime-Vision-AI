import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { BookmarkCheck, CheckCircle2, Trash2 } from "lucide-react";

interface SaveHistoryPromptProps {
  caseId: number;
  defaultTitle: string;
  alreadySaved: boolean;
  onSaveCase: (title: string) => Promise<void>;
  onDiscard: () => void;
}

export default function SaveHistoryPrompt({
  caseId,
  defaultTitle,
  alreadySaved,
  onSaveCase,
  onDiscard,
}: SaveHistoryPromptProps) {
  const [title, setTitle] = useState(defaultTitle);
  const [saving, setSaving] = useState(false);
  const [savedBanner, setSavedBanner] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setTitle(defaultTitle);
    setSavedBanner(false);
    setDismissed(false);
    setError(null);
  }, [caseId, defaultTitle]);

  if (dismissed) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = title.trim();
    if (trimmed.length < 3) {
      setError("Please enter at least 3 characters for the case name.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSaveCase(trimmed);
      setSavedBanner(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save case");
    } finally {
      setSaving(false);
    }
  };

  return (
    <AnimatePresence>
      <motion.section
        initial={{ opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -10 }}
        className="overflow-hidden rounded-2xl border border-cyan-400/35 bg-gradient-to-r from-[#1E293B]/85 via-[#132238]/85 to-[#0F172A]/90 p-5 shadow-cyan-glow backdrop-blur-md"
      >
        {savedBanner ? (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="grid h-9 w-9 place-items-center rounded-xl border border-emerald-400/40 bg-emerald-500/15 text-emerald-300">
                <CheckCircle2 className="h-5 w-5" />
              </span>
              <div>
                <p className="text-sm font-semibold text-emerald-200">
                  Saved to Forensic Case History
                </p>
                <p className="font-mono text-xs text-slate-400">{title}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setDismissed(true)}
              className="btn-ghost !py-1.5 !text-xs"
            >
              Done
            </button>
          </div>
        ) : (
          <form
            onSubmit={(e) => void handleSave(e)}
            className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between"
          >
            <div className="flex items-start gap-3">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-cyan-400/40 bg-cyan-500/15 text-cyan-300">
                <BookmarkCheck className="h-5 w-5" />
              </span>
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  Would you like to save this forensic analysis to your Case
                  History?
                </h3>
                <p className="mt-0.5 text-xs text-slate-400">
                  {alreadySaved
                    ? "Update the dossier title in your sidebar history or discard from active history."
                    : "Name this investigation so you can reopen its evidence, 3D scene, and report anytime."}
                </p>
                {error && (
                  <p className="mt-1 text-xs text-red-300">{error}</p>
                )}
              </div>
            </div>

            <div className="flex flex-1 flex-wrap items-center gap-2 lg:max-w-xl lg:justify-end">
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Case title…"
                className="input min-w-[220px] flex-1 !py-2 !text-xs"
                minLength={3}
                required
              />
              <button
                type="submit"
                disabled={saving}
                className="btn-primary !py-2 !text-xs"
              >
                <BookmarkCheck className="h-3.5 w-3.5" />
                {saving ? "Saving…" : "Save Case"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setDismissed(true);
                  onDiscard();
                }}
                className="btn-ghost !py-2 !text-xs text-slate-300 hover:border-red-400/40 hover:text-red-300"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Discard
              </button>
            </div>
          </form>
        )}
      </motion.section>
    </AnimatePresence>
  );
}
