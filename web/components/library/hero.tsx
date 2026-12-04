import Link from "next/link";

import { buttonClass } from "@/components/ui/field";
import { PlayIcon } from "@/components/ui/icons";
import type { SeriesUpdate } from "@/lib/queries/library";

import { formatAgo, NewBadge, isNew } from "./cards";
import { Cover, CoverBackdrop } from "./cover";

/** Sorotan beranda: seri dengan update paling baru. */
export function Hero({ s }: { s: SeriesUpdate }) {
  const latest = s.latest[0];
  return (
    <section aria-label="Sorotan" className="relative -mx-4 overflow-hidden sm:mx-0 sm:rounded-3xl sm:border sm:border-border">
      <CoverBackdrop storageKey={s.coverKey} />
      <div className="relative flex flex-col gap-6 px-5 py-8 sm:flex-row sm:items-end sm:gap-8 sm:p-10">
        <Link href={`/seri/${s.slug}`} className="block w-36 shrink-0 sm:w-44" tabIndex={-1} aria-hidden>
          <Cover storageKey={s.coverKey} title={s.title} eager className="shadow-2xl shadow-black/60" />
        </Link>
        <div className="min-w-0 space-y-4">
          <div className="flex items-center gap-2 text-xs font-medium text-muted">
            <span className="tracking-widest text-accent-text uppercase">Update terbaru</span>
            {latest && isNew(latest.publishedAt) ? <NewBadge /> : null}
          </div>
          <h1 className="text-2xl leading-tight font-semibold tracking-tight text-balance sm:text-4xl">
            <Link href={`/seri/${s.slug}`} className="hover:text-accent-text">
              {s.title}
            </Link>
          </h1>
          {s.synopsis ? <p className="line-clamp-3 max-w-2xl text-sm leading-relaxed text-muted sm:text-[15px]">{s.synopsis}</p> : null}
          <p className="text-xs text-subtle">
            {s.chapterCount} chapter{latest ? ` · Chapter ${latest.number} terbit ${formatAgo(latest.publishedAt)}` : ""}
          </p>
          <div className="flex flex-wrap gap-2 pt-1">
            {latest ? (
              <Link href={`/baca/${s.slug}/${latest.number}`} className={buttonClass("primary", "lg")}>
                <PlayIcon size={16} className="fill-current" /> Baca Chapter {latest.number}
              </Link>
            ) : null}
            <Link href={`/seri/${s.slug}`} className={buttonClass("secondary", "lg")}>
              Lihat semua chapter
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}
