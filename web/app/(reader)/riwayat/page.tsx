import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Empty, formatAgo } from "@/components/library/cards";
import { Cover } from "@/components/library/cover";
import { SignInPrompt } from "@/components/library/sign-in-prompt";
import { buttonClass } from "@/components/ui/field";
import { ChevronRightIcon, HistoryIcon } from "@/components/ui/icons";
import { ListSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { canSeePrivate, contentOwnerId, getReader } from "@/lib/dal";
import { recentProgress } from "@/lib/queries/library";

export const metadata: Metadata = { title: "Riwayat baca", robots: { index: false, follow: false } };

async function List() {
  const v = await getReader();
  if (!v) {
    return (
      <SignInPrompt
        icon={<HistoryIcon size={22} />}
        title="Lanjutkan dari halaman terakhir"
        text="Dengan akun, posisi bacamu tersimpan otomatis di setiap chapter dan perangkat."
        next="/riwayat"
      />
    );
  }
  const items = await recentProgress(v.userId, await contentOwnerId(), 50, await canSeePrivate());
  if (!items.length) {
    return (
      <Empty action={<Link href="/" className={buttonClass("secondary")}>Mulai membaca</Link>}>
        Belum ada riwayat baca. Chapter yang kamu buka akan muncul di sini.
      </Empty>
    );
  }
  return (
    <ul className="divide-y divide-border overflow-hidden rounded-2xl border border-border bg-surface">
      {items.map((c) => {
        const pct = c.pageCount ? Math.min(100, Math.round((c.pageIdx / c.pageCount) * 100)) : null;
        return (
          <li key={c.id}>
            <Link href={`/baca/${c.seriesSlug}/${c.number}`} className="group flex items-center gap-3.5 p-3 transition hover:bg-surface-2">
              <Cover storageKey={c.coverKey} title={c.seriesTitle} className="w-12 shrink-0 rounded-lg" />
              <div className="min-w-0 flex-1 space-y-1">
                <p className="truncate text-sm font-medium group-hover:text-accent-text">{c.seriesTitle}</p>
                <p className="text-xs text-subtle">
                  Chapter {c.number} · hal. {c.pageIdx}
                  {c.pageCount ? `/${c.pageCount}` : ""} · {formatAgo(c.updatedAt)}
                </p>
                {pct !== null ? (
                  <div className="h-1 w-full max-w-48 overflow-hidden rounded-full bg-surface-3">
                    <div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
                  </div>
                ) : null}
              </div>
              <ChevronRightIcon size={18} className="shrink-0 text-subtle" />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export default function HistoryPage() {
  return (
    <section>
      <SectionTitle as="h1">Riwayat baca</SectionTitle>
      <Suspense fallback={<ListSkeleton />}>
        <List />
      </Suspense>
    </section>
  );
}
