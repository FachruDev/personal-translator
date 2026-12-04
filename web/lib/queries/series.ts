import "server-only";

import { sql } from "drizzle-orm";

import { db } from "@/lib/db";
import type { Glossary } from "@/lib/db/schema";

import { visibleSeries } from "./visibility";

/**
 * Kueri halaman seri & pembaca. `userId` null = tamu (tanpa favorit/progres). Hanya chapter `published` yang
 * pernah keluar dari sini, jadi aman untuk tamu. Seri privat hanya keluar bila `showPrivate` (pemilik).
 */
export type SeriesDetail = {
  id: string;
  slug: string;
  title: string;
  synopsis: string | null;
  coverKey: string | null;
  isFavorite: boolean;
  /** Chapter terakhir yang dibuka pembaca di seri ini (null untuk tamu / belum pernah). */
  continueNumber: string | null;
  chapters: { id: string; number: string; publishedAt: Date | null; pageCount: number | null; read: boolean }[];
};

const NUMBER_RE = /^\d{1,5}(\.\d{1,2})?$/;

/** Halaman seri: sinopsis default = catatan glosarium; sampul default = halaman pertama chapter terbit pertama. */
export async function seriesDetail(
  ownerId: string,
  userId: string | null,
  slug: string,
  showPrivate = false,
): Promise<SeriesDetail | null> {
  const s = await db.execute(sql`
    select s.id, s.slug, s.title, s.synopsis, s.glossary, coalesce(s.cover_key, (
      select p.out_key from chapters c2 join pages p on p.chapter_id = c2.id
      where c2.series_id = s.id and c2.status = 'published' and p.out_key is not null
      order by c2.number, p.idx limit 1)) as cover_key,
      ${userId ? sql`exists(select 1 from favorites f where f.series_id = s.id and f.user_id = ${userId})` : sql`false`} as fav,
      ${
        userId
          ? sql`(select c4.number::text from reading_progress rp join chapters c4 on c4.id = rp.chapter_id
                 where c4.series_id = s.id and c4.status = 'published' and rp.owner_id = ${userId}
                 order by rp.updated_at desc limit 1)`
          : sql`null`
      } as continue_number
    from series s where s.owner_id = ${ownerId} and s.slug = ${slug} ${visibleSeries(showPrivate)}
      and exists(select 1 from chapters c3 where c3.series_id = s.id and c3.status = 'published')`);
  const row = s.rows[0];
  if (!row) return null;
  const ch = await db.execute(sql`
    select c.id, c.number::text as number, c.published_at, c.page_count,
           ${userId ? sql`exists(select 1 from reading_progress rp where rp.chapter_id = c.id and rp.owner_id = ${userId})` : sql`false`} as read
    from chapters c where c.series_id = ${row.id} and c.status = 'published' order by c.number desc`);
  const glossary = (row.glossary ?? {}) as Glossary;
  return {
    id: String(row.id),
    slug: String(row.slug),
    title: String(row.title),
    synopsis: (row.synopsis as string | null) || glossary.notes || null,
    coverKey: (row.cover_key as string | null) ?? null,
    isFavorite: Boolean(row.fav),
    continueNumber: (row.continue_number as string | null) ?? null,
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
  /** Semua nomor chapter terbit (terbaru dulu) untuk pemilih chapter di pembaca. */
  numbers: string[];
  pages: { idx: number; width: number | null; height: number | null; rawKey: string; outKey: string | null }[];
};

export async function readerChapter(
  ownerId: string,
  userId: string | null,
  slug: string,
  number: string,
  showPrivate = false,
): Promise<ReaderChapter | null> {
  if (!NUMBER_RE.test(number)) return null;
  const r = await db.execute(sql`
    select c.id, s.id as series_id, s.slug, s.title, c.number::text as number,
      (select c2.number::text from chapters c2 where c2.series_id = s.id and c2.status = 'published'
         and c2.number < c.number order by c2.number desc limit 1) as prev,
      (select c2.number::text from chapters c2 where c2.series_id = s.id and c2.status = 'published'
         and c2.number > c.number order by c2.number limit 1) as next,
      (select coalesce(jsonb_agg(c2.number::text order by c2.number desc), '[]'::jsonb) from chapters c2
         where c2.series_id = s.id and c2.status = 'published') as numbers,
      ${userId ? sql`(select rp.page_idx from reading_progress rp where rp.chapter_id = c.id and rp.owner_id = ${userId})` : sql`null`} as last_page
    from chapters c join series s on s.id = c.series_id
    where s.owner_id = ${ownerId} and s.slug = ${slug} and c.number = ${number}::numeric and c.status = 'published'
      ${visibleSeries(showPrivate)}`);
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
    numbers: ((row.numbers ?? []) as unknown[]).map(String),
    pages: p.rows.map((x) => ({
      idx: Number(x.idx),
      width: x.width == null ? null : Number(x.width),
      height: x.height == null ? null : Number(x.height),
      rawKey: String(x.raw_key),
      outKey: (x.out_key as string | null) ?? null,
    })),
  };
}

/** Data ringan untuk metadata SEO halaman seri / chapter (tanpa data pembaca). Seri privat tidak pernah keluar. */
export async function seriesMeta(ownerId: string, slug: string, number?: string) {
  if (number !== undefined && !NUMBER_RE.test(number)) return null;
  const r = await db.execute(sql`
    select s.title, coalesce(s.synopsis, s.glossary->>'notes') as synopsis,
           (select count(*)::int from chapters c where c.series_id = s.id and c.status = 'published') as chapters,
           ${
             number !== undefined
               ? sql`exists(select 1 from chapters c where c.series_id = s.id and c.status = 'published'
                     and c.number = ${number}::numeric)`
               : sql`true`
           } as has_chapter
    from series s where s.owner_id = ${ownerId} and s.slug = ${slug} ${visibleSeries(false)}`);
  const x = r.rows[0];
  if (!x || Number(x.chapters) === 0 || !x.has_chapter) return null;
  return { title: String(x.title), synopsis: (x.synopsis as string | null) || null, chapters: Number(x.chapters) };
}

/** Semua seri & chapter terbit untuk sitemap.xml (tanpa seri privat). */
export async function sitemapEntries(ownerId: string) {
  const r = await db.execute(sql`
    select s.slug, c.number::text as number, c.published_at
    from series s join chapters c on c.series_id = s.id
    where s.owner_id = ${ownerId} and c.status = 'published' ${visibleSeries(false)}
    order by s.slug, c.number`);
  return r.rows.map((x) => ({
    slug: String(x.slug),
    number: String(x.number),
    publishedAt: x.published_at ? new Date(String(x.published_at)) : null,
  }));
}

/** Kunci sampul seri (untuk gambar Open Graph, disimpan CDN publik -> seri privat tidak pernah keluar). */
export async function seriesCoverKey(ownerId: string, slug: string): Promise<string | null> {
  const r = await db.execute(sql`
    select coalesce(s.cover_key, (
      select p.out_key from chapters c2 join pages p on p.chapter_id = c2.id
      where c2.series_id = s.id and c2.status = 'published' and p.out_key is not null
      order by c2.number, p.idx limit 1)) as cover_key
    from series s where s.owner_id = ${ownerId} and s.slug = ${slug} ${visibleSeries(false)}
      and exists(select 1 from chapters c3 where c3.series_id = s.id and c3.status = 'published')`);
  return (r.rows[0]?.cover_key as string | null) ?? null;
}
