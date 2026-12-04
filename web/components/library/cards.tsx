import Link from "next/link";

import type { ProgressItem, SeriesCard as SeriesCardData, SeriesUpdate } from "@/lib/queries/library";
import { formatDate } from "@/lib/time";

import { Cover } from "./cover";

export function formatAgo(d: Date | null): string {
  if (!d) return "";
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} mnt lalu`;
  if (s < 86400) return `${Math.round(s / 3600)} jam lalu`;
  if (s < 86400 * 30) return `${Math.round(s / 86400)} hari lalu`;
  return formatDate(d);
}

/** Chapter dianggap "baru" 3 hari setelah terbit. */
export function isNew(d: Date | null): boolean {
  return Boolean(d && Date.now() - d.getTime() < 3 * 86400 * 1000);
}

export function NewBadge({ className = "" }: { className?: string }) {
  return (
    <span className={`rounded-md bg-accent px-1.5 py-0.5 text-[10px] leading-none font-bold tracking-wide text-accent-foreground ${className}`}>
      BARU
    </span>
  );
}

const GRID = "grid grid-cols-2 gap-x-3 gap-y-6 sm:grid-cols-3 sm:gap-x-4 md:grid-cols-4 lg:grid-cols-6";

export function SeriesGrid({ items }: { items: SeriesCardData[] }) {
  return (
    <ul className={GRID}>
      {items.map((s, i) => (
        <li key={s.id}>
          <Link href={`/seri/${s.slug}`} className="group block space-y-2">
            <div className="relative">
              <Cover
                storageKey={s.coverKey}
                title={s.title}
                eager={i < 6}
                className="transition duration-300 group-hover:-translate-y-0.5 group-hover:ring-white/15"
              />
              {isNew(s.lastPublishedAt) ? <NewBadge className="absolute top-2 left-2" /> : null}
            </div>
            <div className="space-y-0.5">
              <p className="line-clamp-2 text-sm leading-snug font-medium transition group-hover:text-accent-text">{s.title}</p>
              <p className="text-xs text-subtle">
                {s.chapterCount} chapter{s.lastPublishedAt ? ` · ${formatAgo(s.lastPublishedAt)}` : ""}
              </p>
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** Kartu update: sampul + 3 chapter terbaru (pola situs komik, tapi rapi & minimal). */
export function UpdateGrid({ items }: { items: SeriesUpdate[] }) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((s) => (
        <li key={s.id} className="flex gap-3.5 rounded-2xl border border-border bg-surface p-3 transition hover:border-border-strong">
          <Link href={`/seri/${s.slug}`} className="block w-[84px] shrink-0" tabIndex={-1} aria-hidden>
            <Cover storageKey={s.coverKey} title={s.title} />
          </Link>
          <div className="flex min-w-0 flex-1 flex-col">
            <Link href={`/seri/${s.slug}`} className="line-clamp-2 text-sm leading-snug font-semibold hover:text-accent-text">
              {s.title}
            </Link>
            <ul className="mt-2 space-y-1">
              {s.latest.map((c) => (
                <li key={c.id}>
                  <Link
                    href={`/baca/${s.slug}/${c.number}`}
                    className="-mx-2 flex items-center justify-between gap-2 rounded-lg px-2 py-1 text-[13px] transition hover:bg-surface-2"
                  >
                    <span className="flex items-center gap-1.5 font-medium">
                      Chapter {c.number}
                      {isNew(c.publishedAt) ? <NewBadge /> : null}
                    </span>
                    <span className="shrink-0 text-xs text-subtle">{formatAgo(c.publishedAt)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function ContinueList({ items }: { items: ProgressItem[] }) {
  return (
    <ul className="no-scrollbar -mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-1 sm:-mx-6 sm:px-6">
      {items.map((c) => {
        const pct = c.pageCount ? Math.min(100, Math.round((c.pageIdx / c.pageCount) * 100)) : 0;
        return (
          <li key={c.id} className="w-[140px] shrink-0 snap-start sm:w-[156px]">
            <Link href={`/baca/${c.seriesSlug}/${c.number}`} className="group block space-y-2">
              <div className="relative">
                <Cover storageKey={c.coverKey} title={c.seriesTitle} />
                <div className="absolute inset-x-0 bottom-0 h-1 overflow-hidden rounded-b-xl bg-black/50">
                  <div className="h-full bg-accent" style={{ width: `${pct}%` }} />
                </div>
              </div>
              <div className="space-y-0.5">
                <p className="line-clamp-1 text-sm font-medium group-hover:text-accent-text">{c.seriesTitle}</p>
                <p className="text-xs text-subtle">
                  Ch. {c.number} · {pct}%
                </p>
              </div>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export function Empty({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-4 rounded-2xl border border-dashed border-border px-6 py-12 text-center">
      <p className="max-w-sm text-sm text-muted">{children}</p>
      {action}
    </div>
  );
}
