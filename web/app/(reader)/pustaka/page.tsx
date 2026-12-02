import type { Metadata } from "next";
import { Suspense } from "react";

import { Empty, SeriesGrid } from "@/components/library/cards";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireViewer } from "@/lib/dal";
import { listSeries } from "@/lib/queries/library";

export const metadata: Metadata = { title: "Pustaka" };

async function Results({ searchParams }: { searchParams: PageProps<"/pustaka">["searchParams"] }) {
  await requireViewer();
  const raw = (await searchParams).q;
  const q = (Array.isArray(raw) ? raw[0] : raw)?.slice(0, 100) ?? "";
  const items = await listSeries(await contentOwnerId(), q);
  return (
    <>
      <form className="flex gap-2" role="search">
        <input
          name="q"
          defaultValue={q}
          placeholder="Cari judul…"
          className="flex-1 rounded-lg border border-border bg-surface-2 px-3 py-2.5 text-base outline-none focus:border-accent"
        />
        <button className="rounded-lg bg-accent px-4 text-sm font-semibold text-accent-foreground">Cari</button>
      </form>
      {items.length ? <SeriesGrid items={items} /> : <Empty>{q ? `Tidak ada judul "${q}".` : "Pustaka masih kosong."}</Empty>}
    </>
  );
}

export default function LibraryPage({ searchParams }: PageProps<"/pustaka">) {
  return (
    <section className="space-y-4">
      <SectionTitle>Pustaka</SectionTitle>
      <Suspense fallback={<SectionSkeleton />}>
        <Results searchParams={searchParams} />
      </Suspense>
    </section>
  );
}
