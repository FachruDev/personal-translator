/**
 * Progres job yang sedang berjalan (jobs.payload.progress, ditulis worker di PC). Format keterangan sama dengan
 * engine/pt/progress.py `describe` agar halaman Status dan tool status MCP konsisten.
 */
export type JobProgress = {
  phase?: string;
  label?: string;
  done?: number;
  total?: number;
  unit?: string;
  step?: string;
  retries?: number;
  last_retry?: string;
  at?: string;
};

export type RunningJob = {
  kind: string;
  attempts: number;
  max: number;
  started: string | null;
  progress: JobProgress | null;
  last_error: string | null;
};

/** Persen 0–100, atau null bila fase ini tidak punya hitungan (mis. koreksi akhir, menunggu GPU). */
export function progressPercent(p: JobProgress | null | undefined): number | null {
  if (!p || typeof p.done !== "number" || typeof p.total !== "number" || p.total <= 0) return null;
  return Math.max(0, Math.min(100, Math.round((100 * p.done) / p.total)));
}

/** Bagian-bagian keterangan, mis. ["132/187 area teks (71%)", "permintaan 8/11", "diulang 2× …", "7 mnt berjalan"]. */
export function progressDetails(job: RunningJob, now = new Date()): string[] {
  const p = job.progress ?? {};
  const parts: string[] = [];
  const pct = progressPercent(p);
  if (pct !== null) parts.push(`${p.done}/${p.total} ${p.unit ?? ""}`.trimEnd() + ` (${pct}%)`);
  else if (typeof p.done === "number") parts.push(`${p.done} ${p.unit ?? ""}`.trimEnd());
  if (p.step) parts.push(p.step);
  if (p.retries) parts.push(`diulang ${p.retries}× (terakhir: ${p.last_retry ?? "?"})`);
  if (job.attempts > 1) {
    parts.push(`percobaan ${job.attempts}/${job.max}` + (job.last_error ? ` — sebelumnya: ${job.last_error.slice(0, 120)}` : ""));
  }
  if (job.started) {
    const mins = Math.max(0, Math.floor((now.getTime() - new Date(job.started).getTime()) / 60000));
    parts.push(`${mins} mnt berjalan`);
  }
  return parts;
}

export function progressLabel(job: RunningJob): string {
  return job.progress?.label ?? `${job.kind} berjalan`;
}
