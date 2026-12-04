import { progressDetails, progressLabel, progressPercent, type RunningJob } from "@/lib/progress";

/** Progres job yang sedang berjalan: label, bilah persen (bila ada hitungan), dan keterangan percobaan ulang. */
export function JobProgress({ job }: { job: RunningJob }) {
  const pct = progressPercent(job.progress);
  const details = progressDetails(job);
  const retried = (job.progress?.retries ?? 0) > 0 || job.attempts > 1;
  return (
    <div className="space-y-1 rounded-xl bg-surface-2 p-2.5">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-foreground">{progressLabel(job)}</span>
        {pct !== null ? <span className="tabular-nums text-muted">{pct}%</span> : null}
      </div>
      <div
        className="h-1.5 overflow-hidden rounded-full bg-border"
        role="progressbar"
        aria-label={progressLabel(job)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct ?? undefined}
      >
        {pct !== null ? (
          <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
        ) : (
          <div className="h-full w-1/3 animate-pulse rounded-full bg-accent/60" />
        )}
      </div>
      {details.length ? (
        <p className={`text-xs ${retried ? "text-warning" : "text-muted"}`}>{details.join(" · ")}</p>
      ) : null}
    </div>
  );
}
