import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Empty, formatAgo } from "@/components/library/cards";
import { Cover } from "@/components/library/cover";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireViewer } from "@/lib/dal";
import { recentProgress } from "@/lib/queries/library";

export const metadata: Metadata = { title: "Riwayat" };

async function List() {
  const v = await requireViewer();
  const items = await recentProgress(v.userId, await contentOwnerId(), 50);
  if (!items.length) return <Empty>Belum ada riwayat baca.</Empty>;
  return (
    <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface">
      {items.map((c) => (
        <li key={c.id}>
          <Link href={`/baca/${c.seriesSlug}/${c.number}`} className="flex items-center gap-3 p-3 hover:bg-surface-2">
            <Cover storageKey={c.coverKey} title={c.seriesTitle} className="w-12 shrink-0" />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{c.seriesTitle}</p>
              <p className="text-xs text-muted">
                Ch. {c.number} · hal. {c.pageIdx}
                {c.pageCount ? `/${c.pageCount}` : ""} · {formatAgo(c.updatedAt)}
              </p>
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function HistoryPage() {
  return (
    <section>
      <SectionTitle>Riwayat</SectionTitle>
      <Suspense fallback={<SectionSkeleton />}>
        <List />
      </Suspense>
    </section>
  );
}
