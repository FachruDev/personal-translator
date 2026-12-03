import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { AutoRefresh } from "@/components/admin/auto-refresh";
import { JobProgress } from "@/components/admin/job-progress";
import { GuardGpuCode, ManualGpuCode } from "@/components/admin/manual-gpu-code";
import { RetryMenu } from "@/components/admin/retry-menu";
import { StatusBadge } from "@/components/admin/status-badge";
import { formatAgo } from "@/components/library/cards";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminChapters, lastBatch, recentEvents, recentRequests, workerState } from "@/lib/queries/admin";
import { formatClock, formatDateTime } from "@/lib/time";

export const metadata: Metadata = { title: "Status" };

async function Overview() {
  await requireOwner();
  const owner = await contentOwnerId();
  const [w, batch, chapters, requests, events] = await Promise.all([
    workerState(),
    lastBatch(),
    adminChapters(owner, true),
    recentRequests(owner),
    recentEvents(),
  ]);
  return (
    <>
      <AutoRefresh />
      <div className="grid gap-3 sm:grid-cols-2">
        <div className={`rounded-xl border p-4 ${w.alive ? "border-success/40" : "border-danger/40"}`}>
          <p className="text-xs text-muted">Worker di PC</p>
          <p className={`text-lg font-bold ${w.alive ? "text-success" : "text-danger"}`}>{w.alive ? "Hidup" : "Tidak terlihat"}</p>
          <p className="text-xs text-muted">
            {w.seenAt ? `terakhir terlihat ${formatAgo(w.seenAt)}` : "belum pernah terlihat"}
            {!w.alive ? " — nyalakan PC/worker agar link diproses" : ""}
          </p>
        </div>
        <div className="rounded-xl border border-border p-4">
          <p className="text-xs text-muted">Batch GPU terakhir</p>
          {batch ? (
            <>
              <p className="text-sm">
                <StatusBadge status={batch.status === "done" ? "done" : batch.status} /> {batch.pages} hal. ·{" "}
                {batch.backend === "colab" ? "semi-manual" : "otomatis"} ·{" "}
                {batch.gpuSeconds ? `${Math.round(batch.gpuSeconds)} dtk` : "—"} · {formatDateTime(batch.createdAt)} WIB
              </p>
              {batch.backend === "colab" && (batch.status === "running" || batch.status === "preparing") ? (
                <ManualGpuCode batchId={batch.id} />
              ) : null}
            </>
          ) : (
            <p className="text-sm text-muted">Belum ada</p>
          )}
          <GuardGpuCode />
        </div>
      </div>

      <section>
        <SectionTitle action={<Link href="/admin/tambah" className="text-sm text-accent">+ Tambah chapter</Link>}>
          Chapter (aktif & 2 hari terakhir)
        </SectionTitle>
        <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface">
          {chapters.map((c) => (
            <li key={c.id} className="space-y-1.5 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium">
                  {c.title} · Ch. {c.number}
                </p>
                <StatusBadge status={c.status} />
              </div>
              <p className="text-xs text-muted">
                {c.pageCount ?? "?"} hal. · {formatAgo(c.updatedAt)}
                {c.active ? ` · job: ${c.active}` : ""}
                {c.cost ? ` · $${c.cost.toFixed(4)}` : ""}
              </p>
              {c.running ? <JobProgress job={c.running} /> : null}
              {c.status === "needs_review" ? (
                <Link
                  href={`/admin/periksa/${c.id}`}
                  className="inline-block rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-accent-foreground"
                >
                  Periksa gambar →
                </Link>
              ) : null}
              {c.error && c.status !== "published" ? <p className="text-xs text-danger">{c.error.slice(0, 240)}</p> : null}
              <RetryMenu chapterId={c.id} />
            </li>
          ))}
        </ul>
      </section>

      <section>
        <SectionTitle>Permintaan dari web</SectionTitle>
        <ul className="space-y-2 text-sm">
          {requests.map((r) => (
            <li key={r.id} className="rounded-lg border border-border p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{r.action}</span>
                <StatusBadge status={r.status} />
              </div>
              <p className="text-xs text-muted">{formatAgo(r.createdAt)}</p>
              {r.error ? <p className="text-xs text-danger">{r.error.slice(0, 240)}</p> : null}
              {r.result ? <pre className="mt-1 overflow-x-auto text-xs text-muted">{JSON.stringify(r.result, null, 1).slice(0, 600)}</pre> : null}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <SectionTitle>Kejadian terbaru (WIB)</SectionTitle>
        <ul className="space-y-1 font-mono text-xs">
          {events.map((e, i) => (
            <li key={i} className={e.level === "error" ? "text-danger" : e.level === "warn" ? "text-accent" : "text-muted"}>
              {formatClock(e.at)} {e.message.slice(0, 200)}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

export default function AdminStatusPage() {
  return (
    <Suspense fallback={<SectionSkeleton />}>
      <Overview />
    </Suspense>
  );
}
