import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Reader } from "@/components/reader/reader";
import { canSeePrivate, contentOwnerId, getReader } from "@/lib/dal";
import { readerChapter, seriesMeta } from "@/lib/queries/series";
import { SITE_NAME } from "@/lib/site";
import { decodeSlug } from "@/lib/slug";
import { presignImage } from "@/lib/storage";

export async function generateMetadata({ params }: PageProps<"/baca/[slug]/[nomor]">): Promise<Metadata> {
  const { slug: raw, nomor } = await params;
  const slug = decodeSlug(raw);
  const m = slug ? await seriesMeta(await contentOwnerId(), slug, nomor) : null;
  if (!m || !slug) return { title: "Chapter tidak ditemukan", robots: { index: false } };
  const title = `${m.title} Chapter ${nomor} Bahasa Indonesia`;
  const description = `Baca ${m.title} chapter ${nomor} bahasa Indonesia gratis di ${SITE_NAME}. ${m.synopsis ?? ""}`
    .trim()
    .slice(0, 300);
  return {
    title,
    description,
    alternates: { canonical: `/baca/${slug}/${nomor}` },
    openGraph: { type: "article", title, description, url: `/baca/${slug}/${nomor}`, images: [{ url: `/sampul/${slug}` }] },
  };
}

async function Chapter({ params }: { params: PageProps<"/baca/[slug]/[nomor]">["params"] }) {
  const { slug: raw, nomor } = await params;
  const slug = decodeSlug(raw);
  if (!slug) notFound();
  const v = await getReader();
  const ch = await readerChapter(await contentOwnerId(), v?.userId ?? null, slug, nomor, await canSeePrivate());
  if (!ch) notFound();
  // URL presigned berumur pendek, hanya untuk chapter yang sudah terbit (bucket tetap privat)
  const pages = await Promise.all(
    ch.pages.map(async (p) => ({
      idx: p.idx,
      width: p.width,
      height: p.height,
      raw: await presignImage(p.rawKey),
      out: p.outKey ? await presignImage(p.outKey) : null,
    })),
  );
  return (
    <Reader
      chapterId={ch.id}
      seriesSlug={ch.seriesSlug}
      seriesTitle={ch.seriesTitle}
      number={ch.number}
      numbers={ch.numbers}
      prev={ch.prev}
      next={ch.next}
      initialPage={ch.lastPage}
      signedIn={Boolean(v)}
      pages={pages}
    />
  );
}

export default function ReadPage({ params }: PageProps<"/baca/[slug]/[nomor]">) {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen flex-col items-center justify-center gap-3 text-sm text-muted">
          <span className="size-6 animate-spin rounded-full border-2 border-border-strong border-t-accent" aria-hidden />
          Memuat chapter…
        </div>
      }
    >
      <Chapter params={params} />
    </Suspense>
  );
}
