import Link from "next/link";
import { Suspense } from "react";

import { ChapterList, ContinueList, Empty } from "@/components/library/cards";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireViewer } from "@/lib/dal";
import { latestChapters, recentProgress } from "@/lib/queries/library";

async function Continue() {
  const v = await requireViewer();
  const items = await recentProgress(v.userId, await contentOwnerId());
  if (items.length === 0) return null;
  return (
    <section>
      <SectionTitle>Lanjutkan membaca</SectionTitle>
      <ContinueList items={items} />
    </section>
  );
}

async function Latest() {
  await requireViewer();
  const items = await latestChapters(await contentOwnerId(), 15);
  return (
    <section>
      <SectionTitle action={<Link href="/pustaka" className="text-sm text-accent">Semua seri →</Link>}>
        Update terbaru
      </SectionTitle>
      {items.length ? <ChapterList items={items} /> : <Empty>Belum ada chapter yang terbit.</Empty>}
    </section>
  );
}

export default function HomePage() {
  return (
    <>
      <Suspense fallback={<SectionSkeleton />}>
        <Continue />
      </Suspense>
      <Suspense fallback={<SectionSkeleton />}>
        <Latest />
      </Suspense>
    </>
  );
}
