import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { PageHeader } from "@/components/admin/page-header";
import { ChevronRightIcon } from "@/components/ui/icons";
import { ListSkeleton } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminSeriesList } from "@/lib/queries/admin";

export const metadata: Metadata = { title: "Seri" };

function Tag({ on, children }: { on: boolean; children: React.ReactNode }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-[11px] ${on ? "bg-success/15 text-success" : "bg-surface-3 text-subtle"}`}>
      {children}
    </span>
  );
}

async function List() {
  await requireOwner();
  const items = await adminSeriesList(await contentOwnerId());
  if (!items.length) return <p className="text-sm text-muted">Belum ada seri.</p>;
  return (
    <ul className="divide-y divide-border overflow-hidden rounded-2xl border border-border bg-surface">
      {items.map((s) => (
        <li key={s.id}>
          <Link href={`/admin/seri/${s.slug}`} className="flex items-center gap-3 px-4 py-3.5 transition hover:bg-surface-2">
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{s.title}</p>
              <p className="truncate text-xs text-subtle">
                /{s.slug} · {s.chapters} chapter
              </p>
            </div>
            {s.isPrivate ? (
              <span className="shrink-0 rounded-full bg-danger/15 px-2 py-0.5 text-[11px] font-medium text-danger">privat</span>
            ) : null}
            <div className="hidden gap-1.5 sm:flex">
              <Tag on={s.hasSynopsis}>sinopsis</Tag>
              <Tag on={s.hasCover}>sampul kustom</Tag>
            </div>
            <ChevronRightIcon size={18} className="shrink-0 text-subtle" />
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function AdminSeriesPage() {
  return (
    <>
      <PageHeader title="Seri" description="Atur judul tampilan, sinopsis, sampul, dan glosarium terjemahan." />
      <Suspense fallback={<ListSkeleton />}>
        <List />
      </Suspense>
    </>
  );
}
