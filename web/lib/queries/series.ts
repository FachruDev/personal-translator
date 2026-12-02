import "server-only";

import { sql } from "drizzle-orm";

import { db } from "@/lib/db";
import type { Glossary } from "@/lib/db/schema";

export type SeriesDetail = {
  id: string;
  slug: string;
  title: string;
  synopsis: string | null;
  coverKey: string | null;
  isFavorite: boolean;
  chapters: { id: string; number: string; publishedAt: Date | null; pageCount: number | null; read: boolean }[];
};

/** Halaman seri: sinopsis default = catatan glosarium; sampul default = halaman pertama chapter terbit pertama. */
export async function seriesDetail(ownerId: string, userId: string, slug: string): Promise<SeriesDetail | null> {
  const s = await db.execute(sql`
    select s.id, s.slug, s.title, s.synopsis, s.glossary, coalesce(s.cover_key, (
      select p.out_key from chapters c2 join pages p on p.chapter_id = c2.id
      where c2.series_id = s.id and c2.status = 'published' and p.out_key is not null
      order by c2.number, p.idx limit 1)) as cover_key,
      exists(select 1 from favorites f where f.series_id = s.id and f.user_id = ${userId}) as fav
    from series s where s.owner_id = ${ownerId} and s.slug = ${slug}
      and exists(select 1 from chapters c3 where c3.series_id = s.id and c3.status = 'published')`);
  const row = s.rows[0];
  if (!row) return null;
  const ch = await db.execute(sql`
    select c.id, c.number::text as number, c.published_at, c.page_count,
           exists(select 1 from reading_progress rp where rp.chapter_id = c.id and rp.owner_id = ${userId}) as read
    from chapters c where c.series_id = ${row.id} and c.status = 'published' order by c.number desc`);
  const glossary = (row.glossary ?? {}) as Glossary;
  return {
    id: String(row.id),
    slug: String(row.slug),
    title: String(row.title),
    synopsis: (row.synopsis as string | null) || glossary.notes || null,
    coverKey: (row.cover_key as string | null) ?? null,
    isFavorite: Boolean(row.fav),
    chapters: ch.rows.map((c) => ({
      id: String(c.id),
      number: String(c.number),
      publishedAt: c.published_at ? new Date(String(c.published_at)) : null,
      pageCount: c.page_count == null ? null : Number(c.page_count),
      read: Boolean(c.read),
    })),
  };
}

export type ReaderChapter = {
  id: string;
  seriesId: string;
  seriesSlug: string;
  seriesTitle: string;
  number: string;
  prev: string | null;
  next: string | null;
  lastPage: number | null;
  pages: { idx: number; width: number | null; height: number | null; rawKey: string; outKey: string | null }[];
};

export async function readerChapter(
  ownerId: string,
  userId: string,
  slug: string,
  number: string,
): Promise<ReaderChapter | null> {
  if (!/^\d{1,5}(\.\d{1,2})?$/.test(number)) return null;
  const r = await db.execute(sql`
    select c.id, s.id as series_id, s.slug, s.title, c.number::text as number,
      (select c2.number::text from chapters c2 where c2.series_id = s.id and c2.status = 'published'
         and c2.number < c.number order by c2.number desc limit 1) as prev,
      (select c2.number::text from chapters c2 where c2.series_id = s.id and c2.status = 'published'
         and c2.number > c.number order by c2.number limit 1) as next,
      (select rp.page_idx from reading_progress rp where rp.chapter_id = c.id and rp.owner_id = ${userId}) as last_page
    from chapters c join series s on s.id = c.series_id
    where s.owner_id = ${ownerId} and s.slug = ${slug} and c.number = ${number}::numeric and c.status = 'published'`);
  const row = r.rows[0];
  if (!row) return null;
  const p = await db.execute(sql`
    select idx, width, height, raw_key, out_key from pages where chapter_id = ${row.id} order by idx`);
  return {
    id: String(row.id),
    seriesId: String(row.series_id),
    seriesSlug: String(row.slug),
    seriesTitle: String(row.title),
    number: String(row.number),
    prev: (row.prev as string | null) ?? null,
    next: (row.next as string | null) ?? null,
    lastPage: row.last_page == null ? null : Number(row.last_page),
    pages: p.rows.map((x) => ({
      idx: Number(x.idx),
      width: x.width == null ? null : Number(x.width),
      height: x.height == null ? null : Number(x.height),
      rawKey: String(x.raw_key),
      outKey: (x.out_key as string | null) ?? null,
    })),
  };
}
