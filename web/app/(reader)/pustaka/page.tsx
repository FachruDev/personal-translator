import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Empty, SeriesGrid } from "@/components/library/cards";
import { inputClass } from "@/components/ui/field";
import { SearchIcon } from "@/components/ui/icons";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { canSeePrivate, contentOwnerId } from "@/lib/dal";
import { listSeries, type SeriesSort } from "@/lib/queries/library";

export const metadata: Metadata = {
  title: "Pustaka komik",
  description: "Semua webtoon dan manhwa terjemahan bahasa Indonesia di ryuartcomic.",
  alternates: { canonical: "/pustaka" },
};

const SORTS: { key: SeriesSort; label: string }[] = [
  { key: "terbaru", label: "Terbaru" },
  { key: "judul", label: "A–Z" },
];

function first(v: string | string[] | undefined): string {
  return (Array.isArray(v) ? v[0] : v) ?? "";
}

async function Results({ searchParams }: { searchParams: PageProps<"/pustaka">["searchParams"] }) {
  const sp = await searchParams;
  const q = first(sp.q).slice(0, 100).trim();
  const sort: SeriesSort = first(sp.urut) === "judul" ? "judul" : "terbaru";
  const items = await listSeries(await contentOwnerId(), q, sort, await canSeePrivate());
  const href = (s: SeriesSort) => {
    const p = new URLSearchParams();
    if (q) p.set("q", q);
    if (s !== "terbaru") p.set("urut", s);
    const qs = p.toString();
    return qs ? `/pustaka?${qs}` : "/pustaka";
  };
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <form role="search" className="relative flex-1">
          <SearchIcon size={18} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-subtle" />
          <input
            name="q"
            type="search"
            defaultValue={q}
            placeholder="Cari judul komik…"
            aria-label="Cari judul komik"
            maxLength={100}
            className={`${inputClass} pl-10`}
          />
          {sort !== "terbaru" ? <input type="hidden" name="urut" value={sort} /> : null}
        </form>
        <nav aria-label="Urutkan" className="flex gap-1 rounded-xl border border-border bg-surface p-1">
          {SORTS.map((s) => (
            <Link
              key={s.key}
              href={href(s.key)}
              aria-current={s.key === sort ? "page" : undefined}
              className={`rounded-lg px-3 py-1.5 text-sm transition ${
                s.key === sort ? "bg-surface-3 font-medium text-foreground" : "text-muted hover:text-foreground"
              }`}
            >
              {s.label}
            </Link>
          ))}
        </nav>
      </div>
      {q ? (
        <p className="text-sm text-muted">
          {items.length} hasil untuk “{q}”
        </p>
      ) : null}
      {items.length ? (
        <SeriesGrid items={items} />
      ) : (
        <Empty>{q ? `Tidak ada komik berjudul “${q}”.` : "Pustaka masih kosong."}</Empty>
      )}
    </div>
  );
}

export default function LibraryPage({ searchParams }: PageProps<"/pustaka">) {
  return (
    <section>
      <SectionTitle as="h1" description="Semua komik yang sudah diterjemahkan ke bahasa Indonesia.">
        Pustaka
      </SectionTitle>
      <Suspense fallback={<SectionSkeleton count={12} />}>
        <Results searchParams={searchParams} />
      </Suspense>
    </section>
  );
}
