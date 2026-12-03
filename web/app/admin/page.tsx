import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { AutoRefresh } from "@/components/admin/auto-refresh";
import { ChapterList } from "@/components/admin/chapter-list";
import { GuardGpuCode, ManualGpuCode } from "@/components/admin/manual-gpu-code";
import { StatusBadge } from "@/components/admin/status-badge";
import { StatusFilterBar } from "@/components/admin/status-filter-bar";
import { formatAgo } from "@/components/library/cards";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import {
  adminChapters,
  chapterStatusCounts,
  lastBatch,
  recentEvents,
  recentRequests,
  workerState,
} from "@/lib/queries/admin";
import { countByFilter, parseFilter } from "@/lib/status-filter";
import { formatClock, formatDateTime } from "@/lib/time";

export const metadata: Metadata = { title: "Status" };

async function Overview({ searchParams }: { searchParams: PageProps<"/admin">["searchParams"] }) {
  await requireOwner();
  const owner = await contentOwnerId();
  const filter = parseFilter((await searchParams).f);
  // "aktif" = tampilan lama (belum terbit / 2 hari terakhir); filter lain = semua chapter berstatus itu
  const list =
    filter.key === "aktif" ? adminChapters(owner, true) : adminChapters(owner, false, 100, filter.statuses ?? undefined);
  const [w, batch, chapters, counts, requests, events] = await Promise.all([
    workerState(),
    lastBatch(),
    list,
    chapterStatusCounts(owner),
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
          Chapter {filter.key === "aktif" ? "(aktif & 2 hari terakhir)" : `· ${filter.label}`}
        </SectionTitle>
        <div className="space-y-3">
          <StatusFilterBar active={filter.key} counts={countByFilter(counts)} />
          <ChapterList
            chapters={chapters}
            empty={filter.key === "aktif" ? "Belum ada chapter aktif." : `Tidak ada chapter di kelompok “${filter.label}”.`}
          />
          {filter.key !== "aktif" && chapters.length === 100 ? (
            <p className="text-xs text-muted">Menampilkan 100 chapter terbaru di kelompok ini.</p>
          ) : null}
        </div>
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

export default function AdminStatusPage({ searchParams }: PageProps<"/admin">) {
  return (
    <Suspense fallback={<SectionSkeleton />}>
      <Overview searchParams={searchParams} />
    </Suspense>
  );
}
