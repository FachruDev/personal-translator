import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Reader } from "@/components/reader/reader";
import { contentOwnerId, requireViewer } from "@/lib/dal";
import { readerChapter } from "@/lib/queries/series";
import { presignGet } from "@/lib/storage";

async function Chapter({ params }: { params: PageProps<"/baca/[slug]/[nomor]">["params"] }) {
  const v = await requireViewer();
  const { slug, nomor } = await params;
  const ch = await readerChapter(await contentOwnerId(), v.userId, decodeURIComponent(slug), nomor);
  if (!ch) notFound();
  // URL presigned ±1 jam, dibuat di server hanya untuk pengguna yang login (bucket tetap privat)
  const pages = await Promise.all(
    ch.pages.map(async (p) => ({
      idx: p.idx,
      width: p.width,
      height: p.height,
      raw: await presignGet(p.rawKey),
      out: p.outKey ? await presignGet(p.outKey) : null,
    })),
  );
  return (
    <Reader
      chapterId={ch.id}
      seriesSlug={ch.seriesSlug}
      seriesTitle={ch.seriesTitle}
      number={ch.number}
      prev={ch.prev}
      next={ch.next}
      initialPage={ch.lastPage}
      pages={pages}
    />
  );
}

export default function ReadPage({ params }: PageProps<"/baca/[slug]/[nomor]">) {
  return (
    <Suspense fallback={<div className="flex min-h-screen items-center justify-center text-sm text-muted">Memuat chapter…</div>}>
      <Chapter params={params} />
    </Suspense>
  );
}
