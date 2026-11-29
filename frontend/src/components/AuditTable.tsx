import type { AuditEntry } from "../api/types";
import { formatDate } from "../api/client";

export default function AuditTable({ entries }: { entries: AuditEntry[] }) {
  if (!entries.length) {
    return <p className="p-4 text-sm text-slate-500">No audit entries yet.</p>;
  }

  return (
    <div className="max-h-[420px] overflow-auto">
      <table className="w-full text-left text-[12.5px]">
        <thead className="sticky top-0 bg-ink-900 text-slate-500">
          <tr>
            <th className="px-4 py-2 font-medium">Timestamp</th>
            <th className="px-4 py-2 font-medium">Actor</th>
            <th className="px-4 py-2 font-medium">Action</th>
            <th className="px-4 py-2 font-medium">Entity</th>
            <th className="px-4 py-2 font-medium">Detail</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.id} className="table-row">
              <td className="whitespace-nowrap px-4 py-2 font-mono text-[11px] text-slate-400">
                {formatDate(entry.timestamp)}
              </td>
              <td className="px-4 py-2 text-slate-300">{entry.user_name ?? "system"}</td>
              <td className="px-4 py-2 font-mono text-[11.5px] text-accent-soft">
                {entry.action}
              </td>
              <td className="px-4 py-2 text-slate-400">
                {entry.entity_type ?? "—"}
                {entry.entity_id ? ` #${entry.entity_id}` : ""}
              </td>
              <td className="max-w-[280px] truncate px-4 py-2 font-mono text-[11px] text-slate-500">
                {entry.details ? JSON.stringify(entry.details) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
