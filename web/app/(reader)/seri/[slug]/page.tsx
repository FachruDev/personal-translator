import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { AiNotice } from "@/components/library/ai-notice";
import { formatAgo, isNew, NewBadge } from "@/components/library/cards";
import { Cover, CoverBackdrop } from "@/components/library/cover";
import { FavoriteButton } from "@/components/library/favorite-button";
import { buttonClass } from "@/components/ui/field";
import { CheckIcon, PlayIcon } from "@/components/ui/icons";
import { Skeleton } from "@/components/ui/skeleton";
import { canSeePrivate, contentOwnerId, getReader } from "@/lib/dal";
import { seriesDetail, seriesMeta } from "@/lib/queries/series";
import { SITE_NAME } from "@/lib/site";
import { decodeSlug } from "@/lib/slug";

export async function generateMetadata({ params }: PageProps<"/seri/[slug]">): Promise<Metadata> {
  const slug = decodeSlug((await params).slug);
  const m = slug ? await seriesMeta(await contentOwnerId(), slug) : null;
  if (!m || !slug) return { title: "Komik tidak ditemukan", robots: { index: false } };
  const description = (
    m.synopsis ?? `Baca ${m.title} bahasa Indonesia, ${m.chapters} chapter, gratis di ${SITE_NAME}.`
  ).slice(0, 300);
  return {
    title: `${m.title} Bahasa Indonesia`,
    description,
    alternates: { canonical: `/seri/${slug}` },
    openGraph: {
      type: "website",
      title: `${m.title} — Baca Bahasa Indonesia`,
      description,
      url: `/seri/${slug}`,
      images: [{ url: `/sampul/${slug}`, alt: `Sampul ${m.title}` }],
    },
  };
}

async function Detail({ params }: { params: PageProps<"/seri/[slug]">["params"] }) {
  const slug = decodeSlug((await params).slug);
  if (!slug) notFound();
  const v = await getReader();
  const s = await seriesDetail(await contentOwnerId(), v?.userId ?? null, slug, await canSeePrivate());
  if (!s) notFound();
  const first = s.chapters.at(-1);
  const latest = s.chapters[0];
  const cont = s.continueNumber;

  return (
    <>
      <section className="relative -mx-4 -mt-6 overflow-hidden sm:-mx-6 sm:-mt-8">
        <CoverBackdrop storageKey={s.coverKey} />
        <div className="relative flex flex-col gap-6 px-4 pt-10 pb-8 sm:flex-row sm:items-end sm:gap-8 sm:px-6 sm:pt-14">
          <Cover storageKey={s.coverKey} title={s.title} eager className="w-40 shrink-0 shadow-2xl shadow-black/60 sm:w-52" />
          <div className="min-w-0 flex-1 space-y-4">
            <div className="space-y-2">
              <p className="text-xs font-medium tracking-widest text-accent-text uppercase">Webtoon · Bahasa Indonesia</p>
              <h1 className="text-2xl leading-tight font-semibold tracking-tight text-balance sm:text-4xl">{s.title}</h1>
              <p className="text-sm text-muted">
                {s.chapters.length} chapter
                {latest?.publishedAt ? ` · update ${formatAgo(latest.publishedAt)}` : ""}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {cont ? (
                <Link href={`/baca/${s.slug}/${cont}`} className={buttonClass("primary", "lg")}>
                  <PlayIcon size={16} className="fill-current" /> Lanjutkan Ch. {cont}
                </Link>
              ) : first ? (
                <Link href={`/baca/${s.slug}/${first.number}`} className={buttonClass("primary", "lg")}>
                  <PlayIcon size={16} className="fill-current" /> Mulai baca
                </Link>
              ) : null}
              {latest && latest.number !== (cont ?? first?.number) ? (
                <Link href={`/baca/${s.slug}/${latest.number}`} className={buttonClass("secondary", "lg")}>
                  Chapter terbaru
                </Link>
              ) : null}
              <FavoriteButton seriesId={s.id} initial={s.isFavorite} signedIn={Boolean(v)} next={`/seri/${s.slug}`} />
            </div>
          </div>
        </div>
      </section>

      <div className="grid gap-10 lg:grid-cols-[1fr_320px]">
        <section aria-labelledby="daftar-chapter" className="order-2 lg:order-1">
          <h2 id="daftar-chapter" className="mb-4 text-lg font-semibold tracking-tight">
            Daftar chapter
          </h2>
          <ul className="grid gap-2 sm:grid-cols-2">
            {s.chapters.map((c) => (
              <li key={c.id}>
                <Link
                  href={`/baca/${s.slug}/${c.number}`}
                  className="group flex items-center justify-between gap-3 rounded-xl border border-border bg-surface px-4 py-3 transition hover:border-border-strong hover:bg-surface-2"
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <span className={`text-sm font-medium ${c.read ? "text-subtle" : "group-hover:text-accent-text"}`}>
                      Chapter {c.number}
                    </span>
                    {isNew(c.publishedAt) ? <NewBadge /> : null}
                    {c.read ? (
                      <>
                        <CheckIcon size={14} className="text-subtle" />
                        <span className="sr-only">(sudah dibaca)</span>
                      </>
                    ) : null}
                  </span>
                  <span className="shrink-0 text-xs text-subtle">{formatAgo(c.publishedAt)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
        <aside className="order-1 space-y-4 lg:order-2">
          {s.synopsis ? (
            <div className="space-y-2">
              <h2 className="text-sm font-semibold text-muted">Sinopsis</h2>
              <p className="text-sm leading-relaxed whitespace-pre-line text-foreground/85">{s.synopsis}</p>
            </div>
          ) : null}
          <AiNotice />
        </aside>
      </div>
    </>
  );
}

export default function SeriesPage({ params }: PageProps<"/seri/[slug]">) {
  return (
    <div className="space-y-10">
      <Suspense
        fallback={
          <div className="flex gap-6 pt-4">
            <Skeleton className="aspect-[3/4] w-40 sm:w-52" />
            <div className="flex-1 space-y-3 pt-10">
              <Skeleton className="h-8 w-2/3" />
              <Skeleton className="h-4 w-1/3" />
              <Skeleton className="h-12 w-60" />
            </div>
          </div>
        }
      >
        <Detail params={params} />
      </Suspense>
    </div>
  );
}
