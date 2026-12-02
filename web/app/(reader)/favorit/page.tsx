import type { Metadata } from "next";
import { Suspense } from "react";

import { Empty, SeriesGrid } from "@/components/library/cards";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireViewer } from "@/lib/dal";
import { favoriteSeries } from "@/lib/queries/library";

export const metadata: Metadata = { title: "Favorit" };

async function List() {
  const v = await requireViewer();
  const items = await favoriteSeries(v.userId, await contentOwnerId());
  return items.length ? <SeriesGrid items={items} /> : <Empty>Belum ada favorit. Tandai seri dari halamannya.</Empty>;
}

export default function FavoritesPage() {
  return (
    <section>
      <SectionTitle>Favorit</SectionTitle>
      <Suspense fallback={<SectionSkeleton />}>
        <List />
      </Suspense>
    </section>
  );
}
