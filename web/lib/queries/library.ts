import "server-only";

import { sql } from "drizzle-orm";

import { db } from "@/lib/db";

import { visibleSeries } from "./visibility";

/**
 * Kueri area baca. Semua dibatasi ke library pemilik konten (`ownerId`) dan hanya chapter `published`.
 * `showPrivate` (dari `canSeePrivate()`) membuka seri privat untuk pemilik; default menutup.
 * SQL ditulis eksplisit agar mudah dibaca dan memakai indeks yang ada.
 */
export type SeriesCard = {
  id: string;
  slug: string;
  title: string;
  coverKey: string | null;
  chapterCount: number;
  lastPublishedAt: Date | null;
};

const coverExpr = sql`coalesce(s.cover_key, (
  select p.out_key from chapters c2 join pages p on p.chapter_id = c2.id
  where c2.series_id = s.id and c2.status = 'published' and p.out_key is not null
  order by c2.number, p.idx limit 1))`;

export type SeriesSort = "terbaru" | "judul";

export async function listSeries(
  ownerId: string,
  q?: string,
  sort: SeriesSort = "terbaru",
  showPrivate = false,
): Promise<SeriesCard[]> {
  const term = q?.trim() ? `%${q.trim().replace(/[%_\\]/g, (m) => `\\${m}`)}%` : null;
  const rows = await db.execute(sql`
    select s.id, s.slug, s.title, ${coverExpr} as cover_key,
           count(c.id) filter (where c.status = 'published')::int as chapter_count,
           max(c.published_at) as last_published_at
    from series s left join chapters c on c.series_id = s.id
    where s.owner_id = ${ownerId} ${visibleSeries(showPrivate)} ${term ? sql`and s.title ilike ${term}` : sql``}
    group by s.id
    having count(c.id) filter (where c.status = 'published') > 0
    order by ${sort === "judul" ? sql`s.title` : sql`max(c.published_at) desc nulls last, s.title`}`);
  return rows.rows.map((r) => ({
    id: String(r.id),
    slug: String(r.slug),
    title: String(r.title),
    coverKey: (r.cover_key as string | null) ?? null,
    chapterCount: Number(r.chapter_count),
    lastPublishedAt: r.last_published_at ? new Date(String(r.last_published_at)) : null,
  }));
}

export type ChapterItem = {
  id: string;
  seriesSlug: string;
  seriesTitle: string;
  number: string;
  publishedAt: Date | null;
  pageCount: number | null;
  coverKey: string | null;
};

export async function latestChapters(ownerId: string, limit = 12, showPrivate = false): Promise<ChapterItem[]> {
  const rows = await db.execute(sql`
    select c.id, s.slug, s.title, c.number::text as number, c.published_at, c.page_count, ${coverExpr} as cover_key
    from chapters c join series s on s.id = c.series_id
    where s.owner_id = ${ownerId} and c.status = 'published' ${visibleSeries(showPrivate)}
    order by c.published_at desc nulls last limit ${limit}`);
  return rows.rows.map(toChapterItem);
}

export type ProgressItem = ChapterItem & { pageIdx: number; updatedAt: Date };

export async function recentProgress(
  userId: string,
  ownerId: string,
  limit = 8,
  showPrivate = false,
): Promise<ProgressItem[]> {
  const rows = await db.execute(sql`
    select c.id, s.slug, s.title, c.number::text as number, c.published_at, c.page_count, ${coverExpr} as cover_key,
           rp.page_idx, rp.updated_at
    from reading_progress rp join chapters c on c.id = rp.chapter_id join series s on s.id = c.series_id
    where rp.owner_id = ${userId} and s.owner_id = ${ownerId} and c.status = 'published' ${visibleSeries(showPrivate)}
    order by rp.updated_at desc limit ${limit}`);
  return rows.rows.map((r) => ({
    ...toChapterItem(r),
    pageIdx: Number(r.page_idx),
    updatedAt: new Date(String(r.updated_at)),
  }));
}

function toChapterItem(r: Record<string, unknown>): ChapterItem {
  return {
    id: String(r.id),
    seriesSlug: String(r.slug),
    seriesTitle: String(r.title),
    number: String(r.number),
    publishedAt: r.published_at ? new Date(String(r.published_at)) : null,
    pageCount: r.page_count == null ? null : Number(r.page_count),
    coverKey: (r.cover_key as string | null) ?? null,
  };
}

export type SeriesUpdate = SeriesCard & {
  synopsis: string | null;
  latest: { id: string; number: string; publishedAt: Date | null }[];
};

/** Beranda: seri diurutkan dari update terbaru, masing-masing dengan maks. 3 chapter terbaru. */
export async function latestUpdates(ownerId: string, limit = 18, showPrivate = false): Promise<SeriesUpdate[]> {
  const rows = await db.execute(sql`
    select s.id, s.slug, s.title, ${coverExpr} as cover_key, coalesce(s.synopsis, s.glossary->>'notes') as synopsis,
           agg.chapter_count, agg.last_published_at, latest.items
    from series s
    join lateral (
      select count(*)::int as chapter_count, max(c.published_at) as last_published_at
      from chapters c where c.series_id = s.id and c.status = 'published'
    ) agg on agg.chapter_count > 0
    cross join lateral (
      select coalesce(jsonb_agg(jsonb_build_object('id', x.id, 'number', x.number::text, 'published_at', x.published_at)
                                order by x.number desc), '[]'::jsonb) as items
      from (select c.id, c.number, c.published_at from chapters c
            where c.series_id = s.id and c.status = 'published' order by c.number desc limit 3) x
    ) latest
    where s.owner_id = ${ownerId} ${visibleSeries(showPrivate)}
    order by agg.last_published_at desc nulls last, s.title
    limit ${limit}`);
  return rows.rows.map((r) => ({
    id: String(r.id),
    slug: String(r.slug),
    title: String(r.title),
    coverKey: (r.cover_key as string | null) ?? null,
    synopsis: (r.synopsis as string | null) || null,
    chapterCount: Number(r.chapter_count),
    lastPublishedAt: r.last_published_at ? new Date(String(r.last_published_at)) : null,
    latest: ((r.items ?? []) as { id: string; number: string; published_at: string | null }[]).map((c) => ({
      id: String(c.id),
      number: String(c.number),
      publishedAt: c.published_at ? new Date(c.published_at) : null,
    })),
  }));
}

export async function favoriteSeries(userId: string, ownerId: string, showPrivate = false): Promise<SeriesCard[]> {
  const all = await listSeries(ownerId, undefined, "terbaru", showPrivate);
  const fav = await db.execute(sql`select series_id from favorites where user_id = ${userId}`);
  const ids = new Set(fav.rows.map((r) => String(r.series_id)));
  return all.filter((s) => ids.has(s.id));
}
