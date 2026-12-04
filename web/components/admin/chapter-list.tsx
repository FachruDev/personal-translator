import Link from "next/link";

import { formatAgo } from "@/components/library/cards";
import type { AdminChapter } from "@/lib/queries/admin";

import { JobProgress } from "./job-progress";
import { RetryMenu } from "./retry-menu";
import { StatusBadge } from "./status-badge";

/** Daftar chapter di halaman Status: status, progres job berjalan, tombol periksa, error, menu ulangi. */
export function ChapterList({ chapters, empty }: { chapters: AdminChapter[]; empty: string }) {
  if (!chapters.length) {
    return <p className="rounded-2xl border border-dashed border-border p-6 text-center text-sm text-muted">{empty}</p>;
  }
  return (
    <ul className="divide-y divide-border overflow-hidden rounded-2xl border border-border bg-surface">
      {chapters.map((c) => (
        <li key={c.id} className="space-y-2 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-medium">
              {c.title} · Ch. {c.number}
            </p>
            <StatusBadge status={c.status} />
          </div>
          <p className="text-xs text-subtle">
            {c.pageCount ?? "?"} hal. · {formatAgo(c.updatedAt)}
            {c.active ? ` · job: ${c.active}` : ""}
            {c.cost ? ` · $${c.cost.toFixed(4)}` : ""}
          </p>
          {c.running ? <JobProgress job={c.running} /> : null}
          {c.status === "needs_review" ? (
            <Link
              href={`/admin/periksa/${c.id}`}
              className="inline-flex h-8 items-center rounded-lg bg-accent px-3 text-xs font-semibold text-accent-foreground hover:bg-accent-hover"
            >
              Periksa gambar →
            </Link>
          ) : null}
          {c.error && c.status !== "published" ? <p className="text-xs text-danger">{c.error.slice(0, 240)}</p> : null}
          <RetryMenu chapterId={c.id} />
        </li>
      ))}
    </ul>
  );
}
