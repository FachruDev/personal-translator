import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { formatAgo } from "@/components/library/cards";
import { Cover } from "@/components/library/cover";
import { FavoriteButton } from "@/components/library/favorite-button";
import { SectionSkeleton } from "@/components/ui/skeleton";
import { contentOwnerId, requireViewer } from "@/lib/dal";
import { seriesDetail } from "@/lib/queries/series";

async function Detail({ params }: { params: PageProps<"/seri/[slug]">["params"] }) {
  const v = await requireViewer();
  const { slug } = await params;
  const s = await seriesDetail(await contentOwnerId(), v.userId, decodeURIComponent(slug));
  if (!s) notFound();
  const first = s.chapters.at(-1);
  return (
    <>
      <div className="flex gap-4">
        <Cover storageKey={s.coverKey} title={s.title} className="w-32 shrink-0 sm:w-40" />
        <div className="min-w-0 space-y-3">
          <h1 className="text-xl font-bold leading-tight sm:text-2xl">{s.title}</h1>
          <p className="text-sm text-muted">{s.chapters.length} chapter</p>
          <div className="flex flex-wrap gap-2">
            {first ? (
              <Link
                href={`/baca/${s.slug}/${first.number}`}
                className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-accent-foreground"
              >
                Mulai dari Ch. {first.number}
              </Link>
            ) : null}
            <FavoriteButton seriesId={s.id} initial={s.isFavorite} />
          </div>
        </div>
      </div>
      {s.synopsis ? <p className="text-sm leading-relaxed text-foreground/85">{s.synopsis}</p> : null}
      <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface">
        {s.chapters.map((c) => (
          <li key={c.id}>
            <Link href={`/baca/${s.slug}/${c.number}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-surface-2">
              <span className={c.read ? "text-muted" : "font-medium"}>
                Chapter {c.number} {c.read ? <span className="ml-1 text-xs">· dibaca</span> : null}
              </span>
              <span className="text-xs text-muted">{formatAgo(c.publishedAt)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

export default function SeriesPage({ params }: PageProps<"/seri/[slug]">) {
  return (
    <div className="space-y-6">
      <Suspense fallback={<SectionSkeleton />}>
        <Detail params={params} />
      </Suspense>
    </div>
  );
}
