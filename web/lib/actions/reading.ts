"use server";

import { and, eq, sql } from "drizzle-orm";
import { refresh } from "next/cache";
import { z } from "zod";

import { canSeePrivate, contentOwnerId, getViewer, requireViewer } from "@/lib/dal";
import { db } from "@/lib/db";
import { favorites, readingProgress } from "@/lib/db/schema";
import { visibleSeries } from "@/lib/queries/visibility";

const uuid = z.string().uuid();

/**
 * Simpan posisi baca (dipanggil reader, di-debounce di klien). Chapter harus milik library, sudah terbit, dan
 * serinya terlihat oleh pembaca ini (seri privat hanya pemilik).
 * Tamu: diabaikan tanpa error (riwayat hanya untuk akun).
 */
export async function saveProgress(chapterId: string, pageIdx: number): Promise<void> {
  const v = await getViewer();
  if (!v || v.mustChangePassword) return;
  const id = uuid.parse(chapterId);
  const page = z.number().int().min(1).max(5000).parse(pageIdx);
  const owner = await contentOwnerId();
  const ok = await db.execute(sql`
    select 1 from chapters c join series s on s.id = c.series_id
    where c.id = ${id} and c.owner_id = ${owner} and c.status = 'published' ${visibleSeries(await canSeePrivate())}`);
  if (!ok.rows[0]) return;
  await db
    .insert(readingProgress)
    .values({ ownerId: v.userId, chapterId: id, pageIdx: page })
    .onConflictDoUpdate({
      target: [readingProgress.ownerId, readingProgress.chapterId],
      set: { pageIdx: page, updatedAt: new Date() },
    });
}

export async function toggleFavorite(seriesId: string): Promise<{ favorite: boolean }> {
  const v = await requireViewer();
  const id = uuid.parse(seriesId);
  const owner = await contentOwnerId();
  const ok = await db.execute(
    sql`select 1 from series s where s.id = ${id} and s.owner_id = ${owner} ${visibleSeries(await canSeePrivate())}`,
  );
  if (!ok.rows[0]) throw new Error("Seri tidak ditemukan.");
  const del = await db
    .delete(favorites)
    .where(and(eq(favorites.userId, v.userId), eq(favorites.seriesId, id)))
    .returning({ s: favorites.seriesId });
  if (del.length === 0) await db.insert(favorites).values({ userId: v.userId, seriesId: id }).onConflictDoNothing();
  refresh();
  return { favorite: del.length === 0 };
}
