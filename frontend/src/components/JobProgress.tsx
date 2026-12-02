import type { Job } from "../api/types";
import { MODULE_LABELS } from "../api/types";

const STATUS: Record<Job["status"], string> = {
  QUEUED: "border-white/15 bg-white/5 text-slate-400",
  RUNNING: "border-accent/50 bg-accent/10 text-accent-soft animate-pulse",
  DONE: "border-ok/40 bg-ok/10 text-emerald-300",
  FAILED: "border-danger/50 bg-danger/10 text-red-300",
};

export default function JobProgress({ jobs }: { jobs: Job[] }) {
  if (!jobs.length) return null;

  return (
    <div className="flex flex-wrap gap-2">
      {jobs.map((job) => (
        <span
          key={job.id}
          className={`chip ${STATUS[job.status]}`}
          title={job.error ?? undefined}
        >
          {MODULE_LABELS[job.module_name] ?? job.module_name}
          <span className="font-mono text-[10px] opacity-80">{job.status}</span>
        </span>
      ))}
    </div>
  );
}
