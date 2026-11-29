import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, formatDate } from "../api/client";
import type { CaseSummary } from "../api/types";
import DisclaimerBanner from "../components/DisclaimerBanner";

const STATUS_STYLE: Record<string, string> = {
  OPEN: "border-sky-400/40 bg-sky-400/10 text-sky-300",
  UNDER_REVIEW: "border-warn/40 bg-warn/10 text-amber-300",
  CLOSED: "border-slate-500/40 bg-slate-500/10 text-slate-400",
};

export default function CaseDashboard() {
  const navigate = useNavigate();
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [saving, setSaving] = useState(false);

  const load = () => {
    setLoading(true);
    api
      .listCases()
      .then(setCases)
      .catch((cause) => setError(cause.message))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const created = await api.createCase({
        title: title.trim(),
        summary: summary.trim() || undefined,
      });
      setShowNew(false);
      setTitle("");
      setSummary("");
      navigate(`/cases/${created.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create case");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Cases</h1>
          <p className="text-[12.5px] text-slate-500">
            {cases.length} case{cases.length === 1 ? "" : "s"} ·{" "}
            {cases.reduce((total, item) => total + item.pending_reviews, 0)} results awaiting
            review
          </p>
        </div>
        <button className="btn-primary" onClick={() => setShowNew((value) => !value)}>
          + New case
        </button>
      </div>

      <DisclaimerBanner compact />

      {showNew && (
        <form onSubmit={create} className="panel space-y-3 p-4">
          <div>
            <label className="label mb-1 block" htmlFor="case-title">
              Title
            </label>
            <input
              id="case-title"
              className="input"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="ATM vestibule incident"
              minLength={3}
              required
            />
          </div>
          <div>
            <label className="label mb-1 block" htmlFor="case-summary">
              Summary (optional)
            </label>
            <textarea
              id="case-summary"
              className="input min-h-[70px]"
              value={summary}
              onChange={(event) => setSummary(event.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-ghost" onClick={() => setShowNew(false)}>
              Cancel
            </button>
            <button className="btn-primary" disabled={saving}>
              {saving ? "Creating…" : "Create case"}
            </button>
          </div>
        </form>
      )}

      {error && (
        <p className="rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-[12px] text-red-300">
          {error}
        </p>
      )}

      <div className="panel overflow-hidden">
        <table className="w-full text-left text-[13px]">
          <thead className="bg-white/[0.03] text-[11px] uppercase tracking-wider text-slate-500">
            <tr>
              <th className="px-4 py-2.5 font-medium">Case</th>
              <th className="px-4 py-2.5 font-medium">Title</th>
              <th className="px-4 py-2.5 font-medium">Status</th>
              <th className="px-4 py-2.5 text-right font-medium">Evidence</th>
              <th className="px-4 py-2.5 text-right font-medium">Results</th>
              <th className="px-4 py-2.5 text-right font-medium">Pending</th>
              <th className="px-4 py-2.5 font-medium">Opened</th>
            </tr>
          </thead>
          <tbody>
            {cases.map((item) => (
              <tr
                key={item.id}
                className="table-row cursor-pointer"
                onClick={() => navigate(`/cases/${item.id}`)}
              >
                <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[12px] text-accent-soft">
                  {item.case_number}
                </td>
                <td className="px-4 py-2.5 text-slate-200">{item.title}</td>
                <td className="px-4 py-2.5">
                  <span className={`chip ${STATUS_STYLE[item.status]}`}>
                    {item.status.replace("_", " ")}
                  </span>
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-slate-300">
                  {item.evidence_count}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-slate-300">
                  {item.result_count}
                </td>
                <td className="px-4 py-2.5 text-right font-mono text-amber-300">
                  {item.pending_reviews || "—"}
                </td>
                <td className="whitespace-nowrap px-4 py-2.5 text-[12px] text-slate-500">
                  {formatDate(item.created_at)}
                </td>
              </tr>
            ))}
            {!cases.length && !loading && (
              <tr>
                <td colSpan={7} className="px-4 py-10 text-center text-sm text-slate-500">
                  No cases yet. Create one, or run the seed script to load the demo set.
                </td>
              </tr>
            )}
          </tbody>
        </table>
        {loading && <p className="px-4 py-3 text-[12px] text-slate-500">Loading…</p>}
      </div>
    </div>
  );
}
