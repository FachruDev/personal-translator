import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { AutoRefresh } from "@/components/admin/auto-refresh";
import { ChapterList } from "@/components/admin/chapter-list";
import { GuardGpuCode, ManualGpuCode } from "@/components/admin/manual-gpu-code";
import { PageHeader } from "@/components/admin/page-header";
import { StatusBadge } from "@/components/admin/status-badge";
import { StatusFilterBar } from "@/components/admin/status-filter-bar";
import { formatAgo } from "@/components/library/cards";
import { buttonClass } from "@/components/ui/field";
import { PlusIcon } from "@/components/ui/icons";
import { Card, ListSkeleton, SectionTitle, Skeleton } from "@/components/ui/skeleton";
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

function Stat({ label, value, hint, tone = "default" }: { label: string; value: string; hint?: string; tone?: "default" | "good" | "bad" | "warn" }) {
  const color = { default: "text-foreground", good: "text-success", bad: "text-danger", warn: "text-warning" }[tone];
  return (
    <Card className="p-4">
      <p className="text-xs font-medium text-subtle">{label}</p>
      <p className={`mt-1 text-xl font-semibold tracking-tight ${color}`}>{value}</p>
      {hint ? <p className="mt-0.5 text-xs text-subtle">{hint}</p> : null}
    </Card>
  );
}

async function Overview({ searchParams }: { searchParams: PageProps<"/admin">["searchParams"] }) {
  await requireOwner();
  const owner = await contentOwnerId();
  const filter = parseFilter((await searchParams).f);
  // "aktif" = belum terbit / 2 hari terakhir; filter lain = semua chapter berstatus itu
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
  const byFilter = countByFilter(counts);
  const needAction = byFilter.perlu ?? 0;
  const inProgress = (byFilter.ambil ?? 0) + (byFilter.gpu ?? 0) + (byFilter.terjemah ?? 0) + (byFilter.render ?? 0);

  return (
    <>
      <AutoRefresh />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Worker di PC"
          value={w.alive ? "Hidup" : "Tidak terlihat"}
          tone={w.alive ? "good" : "bad"}
          hint={w.seenAt ? `terlihat ${formatAgo(w.seenAt)}` : "belum pernah terlihat"}
        />
        <Stat label="Sedang diproses" value={String(inProgress)} hint="ambil · GPU · terjemah · render" />
        <Stat label="Perlu tindakan" value={String(needAction)} tone={needAction ? "warn" : "default"} hint="periksa / gagal / terblokir" />
        <Stat label="Chapter terbit" value={String(byFilter.terbit ?? 0)} hint={`${byFilter.semua ?? 0} chapter total`} />
      </div>

      {!w.alive ? (
        <p className="rounded-xl border border-danger/30 bg-danger/10 px-4 py-3 text-sm text-danger">
          Worker tidak terlihat 15 menit terakhir — nyalakan PC/worker agar link & impor diproses.
        </p>
      ) : null}

      <Card className="p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Batch GPU terakhir</h2>
          {batch ? <StatusBadge status={batch.status === "done" ? "done" : batch.status} /> : null}
        </div>
        {batch ? (
          <p className="mt-1 text-sm text-muted">
            {batch.pages} hal. · {batch.backend === "colab" ? "semi-manual" : "otomatis"} ·{" "}
            {batch.gpuSeconds ? `${Math.round(batch.gpuSeconds)} dtk` : "—"} · {formatDateTime(batch.createdAt)} WIB
          </p>
        ) : (
          <p className="mt-1 text-sm text-muted">Belum ada batch.</p>
        )}
        {batch?.backend === "colab" && (batch.status === "running" || batch.status === "preparing") ? (
          <ManualGpuCode batchId={batch.id} />
        ) : null}
        <GuardGpuCode />
      </Card>

      <section>
        <SectionTitle
          description={filter.key === "aktif" ? "Belum terbit atau berubah 2 hari terakhir." : `Kelompok: ${filter.label}`}
        >
          Chapter
        </SectionTitle>
        <div className="space-y-3">
          <StatusFilterBar active={filter.key} counts={byFilter} />
          <ChapterList
            chapters={chapters}
            empty={filter.key === "aktif" ? "Belum ada chapter aktif." : `Tidak ada chapter di kelompok “${filter.label}”.`}
          />
          {filter.key !== "aktif" && chapters.length === 100 ? (
            <p className="text-xs text-subtle">Menampilkan 100 chapter terbaru di kelompok ini.</p>
          ) : null}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section>
          <SectionTitle>Permintaan dari web</SectionTitle>
          {requests.length ? (
            <ul className="divide-y divide-border overflow-hidden rounded-2xl border border-border bg-surface text-sm">
              {requests.map((r) => (
                <li key={r.id} className="space-y-1 p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{r.action}</span>
                    <StatusBadge status={r.status} />
                  </div>
                  <p className="text-xs text-subtle">{formatAgo(r.createdAt)}</p>
                  {r.error ? <p className="text-xs text-danger">{r.error.slice(0, 240)}</p> : null}
                  {r.result ? (
                    <pre className="mt-1 max-h-32 overflow-auto rounded-lg bg-surface-2 p-2 text-xs text-muted">
                      {JSON.stringify(r.result, null, 1).slice(0, 600)}
                    </pre>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">Belum ada permintaan.</p>
          )}
        </section>
        <section>
          <SectionTitle>Kejadian terbaru (WIB)</SectionTitle>
          <Card className="p-3.5">
            <ul className="space-y-1.5 font-mono text-xs">
              {events.map((e, i) => (
                <li
                  key={i}
                  className={e.level === "error" ? "text-danger" : e.level === "warn" ? "text-warning" : "text-muted"}
                >
                  <span className="text-subtle">{formatClock(e.at)}</span> {e.message.slice(0, 200)}
                </li>
              ))}
            </ul>
          </Card>
        </section>
      </div>
    </>
  );
}

export default function AdminStatusPage({ searchParams }: PageProps<"/admin">) {
  return (
    <>
      <PageHeader
        title="Status"
        description="Pantau worker, batch GPU, dan proses setiap chapter. Halaman menyegarkan diri tiap 15 detik."
        actions={
          <Link href="/admin/tambah" className={buttonClass("primary")}>
            <PlusIcon size={16} /> Tambah chapter
          </Link>
        }
      />
      <Suspense
        fallback={
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              {Array.from({ length: 4 }, (_, i) => (
                <Skeleton key={i} className="h-24" />
              ))}
            </div>
            <ListSkeleton />
          </>
        }
      >
        <Overview searchParams={searchParams} />
      </Suspense>
    </>
  );
}
