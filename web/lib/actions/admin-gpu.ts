"use server";

import { contentOwnerId, requireOwner } from "@/lib/dal";
import { presignGet } from "@/lib/storage";

/** Sama dengan PRESIGN_EXPIRES di engine (pt/detect/batch.py). */
const GUARD_TTL = 12 * 60 * 60;

/**
 * Kode notebook penjaga GPU (mode semi): satu baris yang mengunduh skrip penjaga (tanpa rahasia, diunggah worker)
 * lalu berjalan terus dan mengambil setiap batch semi baru lewat penunjuk <owner>/control/gpu-next.json.
 * Kedua URL presigned dibuat saat diminta (tidak disimpan), hanya untuk pemilik, berlaku 12 jam.
 * Kunci storage sama dengan engine: batch.guard_key / batch.pointer_key.
 */
export async function guardGpuCode(): Promise<{ ok: true; code: string } | { ok: false; message: string }> {
  await requireOwner();
  const owner = await contentOwnerId();
  const pointer = await presignGet(`${owner}/control/gpu-next.json`, GUARD_TTL);
  const script = await presignGet(`${owner}/control/gpu-guard.py`, GUARD_TTL);
  return {
    ok: true,
    code: `PT_POINTER = "${pointer}"; import urllib.request as u; exec(u.urlopen("${script}").read().decode("utf-8"))`,
  };
}
