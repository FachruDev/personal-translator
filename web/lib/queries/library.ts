import "server-only";

import { sql } from "drizzle-orm";

import { db } from "@/lib/db";

/**
 * Kueri area baca. Semua dibatasi ke library pemilik konten (`ownerId`) dan hanya chapter `published`.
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

export async function listSeries(ownerId: string, q?: string): Promise<SeriesCard[]> {
  const term = q?.trim() ? `%${q.trim().replace(/[%_\\]/g, (m) => `\\${m}`)}%` : null;
  const rows = await db.execute(sql`
    select s.id, s.slug, s.title, ${coverExpr} as cover_key,
           count(c.id) filter (where c.status = 'published')::int as chapter_count,
           max(c.published_at) as last_published_at
    from series s left join chapters c on c.series_id = s.id
    where s.owner_id = ${ownerId} ${term ? sql`and s.title ilike ${term}` : sql``}
    group by s.id
    having count(c.id) filter (where c.status = 'published') > 0
    order by max(c.published_at) desc nulls last, s.title`);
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

export async function latestChapters(ownerId: string, limit = 12): Promise<ChapterItem[]> {
  const rows = await db.execute(sql`
    select c.id, s.slug, s.title, c.number::text as number, c.published_at, c.page_count, ${coverExpr} as cover_key
    from chapters c join series s on s.id = c.series_id
    where s.owner_id = ${ownerId} and c.status = 'published'
    order by c.published_at desc nulls last limit ${limit}`);
  return rows.rows.map(toChapterItem);
}

export type ProgressItem = ChapterItem & { pageIdx: number; updatedAt: Date };

export async function recentProgress(userId: string, ownerId: string, limit = 8): Promise<ProgressItem[]> {
  const rows = await db.execute(sql`
    select c.id, s.slug, s.title, c.number::text as number, c.published_at, c.page_count, ${coverExpr} as cover_key,
           rp.page_idx, rp.updated_at
    from reading_progress rp join chapters c on c.id = rp.chapter_id join series s on s.id = c.series_id
    where rp.owner_id = ${userId} and s.owner_id = ${ownerId} and c.status = 'published'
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

export async function favoriteSeries(userId: string, ownerId: string): Promise<SeriesCard[]> {
  const all = await listSeries(ownerId);
  const fav = await db.execute(sql`select series_id from favorites where user_id = ${userId}`);
  const ids = new Set(fav.rows.map((r) => String(r.series_id)));
  return all.filter((s) => ids.has(s.id));
}
