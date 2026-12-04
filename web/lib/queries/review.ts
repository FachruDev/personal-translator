import "server-only";

import { sql } from "drizzle-orm";

import { db } from "@/lib/db";
import { presignImage } from "@/lib/storage";

/** Status chapter yang ditahan setelah collect sampai pemilik memeriksanya (engine: jobs.REVIEW_STATUS). */
export const REVIEW_STATUS = "needs_review";

export type ReviewPage = { idx: number; url: string; width: number | null; height: number | null; bytes: number | null };
export type ReviewChapter = {
  id: string;
  title: string;
  slug: string;
  number: string;
  status: string;
  pages: ReviewPage[];
};

/** Chapter + halaman raw (URL presigned 1 jam) untuk halaman Periksa. Dipanggil hanya setelah requireOwner. */
export async function reviewChapter(ownerId: string, chapterId: string): Promise<ReviewChapter | null> {
  const c = await db.execute(sql`
    select c.id, s.title, s.slug, c.number::text as number, c.status
    from chapters c join series s on s.id = c.series_id
    where c.id = ${chapterId} and c.owner_id = ${ownerId}`);
  const ch = c.rows[0];
  if (!ch) return null;
  const p = await db.execute(sql`
    select idx, raw_key, width, height, bytes from pages where chapter_id = ${chapterId} order by idx`);
  const pages = await Promise.all(
    p.rows.map(async (r) => ({
      idx: Number(r.idx),
      url: await presignImage(String(r.raw_key)),
      width: r.width == null ? null : Number(r.width),
      height: r.height == null ? null : Number(r.height),
      bytes: r.bytes == null ? null : Number(r.bytes),
    })),
  );
  return {
    id: String(ch.id),
    title: String(ch.title),
    slug: String(ch.slug),
    number: String(ch.number),
    status: String(ch.status),
    pages,
  };
}
