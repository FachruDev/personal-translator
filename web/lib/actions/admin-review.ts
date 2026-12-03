"use server";

import { sql } from "drizzle-orm";
import { refresh } from "next/cache";
import { z } from "zod";

import { contentOwnerId, requireOwner } from "@/lib/dal";
import { db } from "@/lib/db";
import { REVIEW_STATUS } from "@/lib/queries/review";
import { wakeWorker } from "@/lib/storage";

import type { ActionState } from "./admin-requests";

const schema = z.object({
  chapterId: z.string().uuid(),
  delete: z.array(z.number().int().min(1).max(100000)).max(2000),
  proceed: z.boolean(),
});

/**
 * Hasil pemeriksaan gambar: hapus halaman terpilih (nomor halaman) dan/atau lanjutkan ke scan GPU. Web hanya membuat
 * job `request` (pt_web tidak bisa mengubah tabel pages); worker di PC menjalankannya lewat pt.actions.review,
 * yang memeriksa ulang status chapter dan nomor halaman.
 */
export async function submitReview(input: z.input<typeof schema>): Promise<ActionState> {
  await requireOwner();
  const p = schema.safeParse(input);
  if (!p.success) return { ok: false, message: "Data pemeriksaan tidak valid." };
  const del = [...new Set(p.data.delete)].sort((a, b) => a - b);
  if (!del.length && !p.data.proceed) return { ok: false, message: "Pilih halaman yang dihapus, atau lanjutkan." };
  const owner = await contentOwnerId();
  const r = await db.execute(sql`
    select page_count from chapters where id = ${p.data.chapterId} and owner_id = ${owner} and status = ${REVIEW_STATUS}`);
  const ch = r.rows[0];
  if (!ch) return { ok: false, message: "Chapter tidak sedang menunggu diperiksa." };
  if (del.length >= Number(ch.page_count ?? 0)) return { ok: false, message: "Tidak bisa menghapus semua halaman." };
  const pending = await db.execute(sql`
    select 1 from jobs where kind = 'request' and owner_id = ${owner} and status in ('queued', 'running')
      and payload->>'action' = 'review' and payload->>'chapter_id' = ${p.data.chapterId} limit 1`);
  if (pending.rows[0]) return { ok: false, message: "Pemeriksaan sebelumnya masih diproses worker. Tunggu sebentar." };

  await db.execute(sql`insert into jobs (owner_id, kind, payload) values (${owner}, 'request', ${JSON.stringify({
    action: "review",
    chapter_id: p.data.chapterId,
    delete: del,
    proceed: p.data.proceed,
  })}::jsonb)`);
  try {
    await wakeWorker(owner);
  } catch {
    // tidak fatal: worker tetap mengambil permintaan pada cek berikutnya
  }
  refresh();
  const what = del.length ? `${del.length} halaman akan dihapus` : "Tidak ada halaman yang dihapus";
  return { ok: true, message: `${what}${p.data.proceed ? ", lalu lanjut ke scan GPU" : ""}. Diproses worker di PC.` };
}
