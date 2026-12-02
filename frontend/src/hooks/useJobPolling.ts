import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { Job } from "../api/types";

/**
 * Polls a fixed set of job ids at 1 Hz until every job is terminal.
 * Deliberately not a generic SWR clone: this app polls one thing, once.
 */
export function useJobPolling(jobIds: number[]) {
  const key = useMemo(() => jobIds.join(","), [jobIds]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [polling, setPolling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!key) {
      setJobs([]);
      setPolling(false);
      return;
    }

    const ids = key.split(",").map(Number).filter((n) => Number.isFinite(n));
    let cancelled = false;
    let timer = 0;

    setPolling(true);
    setError(null);

    const tick = async () => {
      try {
        const next = await Promise.all(ids.map((id) => api.job(id)));
        if (cancelled) return;
        setJobs(next);
        const running = next.some(
          (job) => job.status === "QUEUED" || job.status === "RUNNING",
        );
        setPolling(running);
        if (running) timer = window.setTimeout(tick, 1000);
      } catch (cause) {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "Polling failed");
        setPolling(false);
      }
    };

    void tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [key]);

  return { jobs, polling, error };
}
