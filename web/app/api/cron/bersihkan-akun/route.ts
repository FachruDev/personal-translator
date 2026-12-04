import { createHash, timingSafeEqual } from "node:crypto";

import { sql } from "drizzle-orm";

import { db } from "@/lib/db";
import { env } from "@/lib/env";
import { INACTIVE_DAYS } from "@/lib/site";

/**
 * Vercel Cron (vercel.json, sekali sehari): hapus akun pembaca yang tidak aktif INACTIVE_DAYS hari beserta
 * favorit & riwayatnya. Hanya bisa dipanggil dengan CRON_SECRET; penghapusan dijaga fungsi database
 * `purge_inactive_readers` (akun pemilik tidak pernah tersentuh).
 */
function authorized(header: string | null, secret: string | undefined): boolean {
  if (!secret || !header) return false;
  // bandingkan hash berpanjang tetap agar waktu pembandingan tidak membocorkan isi secret
  const a = createHash("sha256").update(header).digest();
  const b = createHash("sha256").update(`Bearer ${secret}`).digest();
  return timingSafeEqual(a, b);
}

export async function GET(req: Request) {
  if (!authorized(req.headers.get("authorization"), env().CRON_SECRET)) {
    return Response.json({ error: "unauthorized" }, { status: 401 });
  }
  const r = await db.execute(sql`select public.purge_inactive_readers(make_interval(days => ${INACTIVE_DAYS})) as n`);
  const deleted = Number(r.rows[0]?.n ?? 0);
  console.info(`[cron] bersihkan-akun: ${deleted} akun pembaca tidak aktif dihapus`);
  return Response.json({ deleted }, { headers: { "Cache-Control": "no-store" } });
}
