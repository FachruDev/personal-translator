"use server";

import { sql } from "drizzle-orm";
import { refresh } from "next/cache";
import { z } from "zod";

import { contentOwnerId, requireOwner } from "@/lib/dal";
import { db } from "@/lib/db";
import { presignGet, presignPut, wakeWorker } from "@/lib/storage";

/**
 * Aksi pengelola yang mengubah pipeline: web hanya membuat job `request` (RLS: pt_web tidak bisa membuat jenis
 * lain); worker di PC menjalankannya lewat pt.actions (desain web §6.2 no. 4). Setiap aksi: requireOwner + zod.
 */
export type ActionState = { ok: boolean; message: string } | null;

const REASONING = z.enum(["default", "medium", "low", "high"]).optional();
/** Mode GPU tahap deteksi: "auto" = Kaggle API, "semi" = pemilik menjalankan kode sementara di notebook. */
const GPU = z.enum(["default", "auto", "semi"]).optional();
const MAX_ZIP = 300 * 1024 * 1024;

/** "default" tidak dikirim: worker memakai bawaan engine.json. */
function opt<T extends string>(v: T | undefined): T | undefined {
  return v === "default" ? undefined : v;
}

async function enqueue(payload: Record<string, unknown>): Promise<void> {
  const owner = await contentOwnerId();
  await db.execute(sql`insert into jobs (owner_id, kind, payload) values (${owner}, 'request', ${JSON.stringify(payload)}::jsonb)`);
  try {
    await wakeWorker(owner);
  } catch {
    // penanda bangun gagal tidak fatal: worker tetap mengambil job pada cek berikutnya (maks ±10 mnt)
  }
}

const urlList = z
  .string()
  .max(20000)
  .transform((s) => [...new Set(s.split(/\s+/).map((u) => u.trim()).filter(Boolean))])
  .pipe(z.array(z.string().url().refine((u) => /^https?:\/\//i.test(u), "hanya http/https")).min(1).max(50));

export async function addLinks(_: ActionState, form: FormData): Promise<ActionState> {
  await requireOwner();
  const urls = urlList.safeParse(form.get("urls") ?? "");
  if (!urls.success) return { ok: false, message: "Isi 1–50 link http/https (pisahkan dengan baris baru)." };
  const reasoning = REASONING.safeParse(form.get("reasoning") || undefined);
  if (!reasoning.success) return { ok: false, message: "Mode berpikir tidak dikenal." };
  const gpu = GPU.safeParse(form.get("gpu") || undefined);
  if (!gpu.success) return { ok: false, message: "Mode GPU tidak dikenal." };
  const review = form.get("review") === "on" ? true : undefined;
  await enqueue({ action: "add_urls", urls: urls.data, reasoning: opt(reasoning.data), gpu: opt(gpu.data), review });
  refresh();
  return { ok: true, message: `${urls.data.length} link dikirim ke worker. Pantau di halaman Status.` };
}

/** Langkah 1 impor zip: URL unggah langsung ke storage (bukan lewat server; batas body Server Action 1 MB). */
export async function zipUploadUrl(fileName: string, size: number): Promise<{ key: string; url: string }> {
  await requireOwner();
  z.string().regex(/\.zip$/i).max(200).parse(fileName);
  z.number().int().min(1).max(MAX_ZIP).parse(size);
  const key = `${await contentOwnerId()}/uploads/${crypto.randomUUID()}.zip`;
  return { key, url: await presignPut(key, "application/zip", size) };
}

const importSchema = z.object({
  key: z.string().regex(/^[0-9a-f-]{36}\/uploads\/[0-9a-f-]{36}\.zip$/),
  series: z.string().trim().min(1).max(120),
  chapter: z.string().trim().regex(/^\d{1,5}(\.\d{1,2})?$/, "nomor chapter, mis. 16 atau 15.5"),
  title: z.string().trim().max(200).optional(),
  site: z.string().trim().max(100).regex(/^[a-z0-9.-]*$/i).optional(),
  reasoning: REASONING,
  gpu: GPU,
  review: z.boolean().optional(),
});

/**
 * Langkah 2 impor zip: setelah unggahan selesai, minta worker mengimpor. Satu zip = satu chapter; form banyak-zip
 * memanggil aksi ini sekali per berkas (setiap berkas divalidasi sendiri).
 */
export async function importZip(input: z.input<typeof importSchema>): Promise<ActionState> {
  await requireOwner();
  const p = importSchema.safeParse(input);
  if (!p.success) return { ok: false, message: p.error.issues[0]?.message ?? "Data impor tidak valid." };
  if (!p.data.key.startsWith(`${await contentOwnerId()}/uploads/`)) return { ok: false, message: "Unggahan tidak valid." };
  await enqueue({
    action: "import_zip",
    key: p.data.key,
    series: p.data.series,
    chapter: p.data.chapter,
    title: p.data.title || undefined,
    site: p.data.site || undefined,
    reasoning: opt(p.data.reasoning),
    gpu: opt(p.data.gpu),
    review: p.data.review || undefined,
  });
  refresh();
  return { ok: true, message: `Zip diterima. Worker akan mengimpor ${p.data.series} chapter ${p.data.chapter}.` };
}

const retrySchema = z.object({
  chapterId: z.string().uuid(),
  stage: z.enum(["collect", "detect", "translate", "publish"]),
  fresh: z.boolean().default(false),
  reasoning: REASONING,
  gpu: GPU,
});

export async function retryChapter(input: z.input<typeof retrySchema>): Promise<ActionState> {
  await requireOwner();
  const p = retrySchema.safeParse(input);
  if (!p.success) return { ok: false, message: "Permintaan ulang tidak valid." };
  const owner = await contentOwnerId();
  const ok = await db.execute(sql`select 1 from chapters where id = ${p.data.chapterId} and owner_id = ${owner}`);
  if (!ok.rows[0]) return { ok: false, message: "Chapter tidak ditemukan." };
  await enqueue({
    action: "retry",
    chapter_id: p.data.chapterId,
    stage: p.data.stage,
    fresh: p.data.fresh && p.data.stage !== "publish",
    reasoning: opt(p.data.reasoning),
    gpu: opt(p.data.gpu),
  });
  refresh();
  return { ok: true, message: `Diulang dari tahap ${p.data.stage}.` };
}

/** Sama dengan PRESIGN_EXPIRES di engine (pt/detect/batch.py): URL di dalam skrip batch berlaku 12 jam. */
const BATCH_URL_TTL = 12 * 60 * 60;

/**
 * Kode sementara batch mode semi: satu baris untuk sel notebook Kaggle/Colab yang mengunduh skrip batch dari
 * storage lalu menjalankannya. URL presigned dibuat saat diminta (tidak disimpan) dan hanya untuk pemilik.
 */
export async function manualGpuCode(batchId: string): Promise<{ ok: true; code: string } | { ok: false; message: string }> {
  await requireOwner();
  if (!z.string().uuid().safeParse(batchId).success) return { ok: false, message: "Batch tidak valid." };
  const owner = await contentOwnerId();
  const r = await db.execute(sql`
    select extract(epoch from now() - created_at) as age from gpu_batches
    where id = ${batchId} and owner_id = ${owner} and backend = 'colab' and status in ('preparing', 'running')`);
  const row = r.rows[0];
  if (!row) return { ok: false, message: "Batch semi-manual tidak ditemukan atau sudah selesai." };
  const left = Math.floor(BATCH_URL_TTL - Number(row.age));
  if (left < 60) return { ok: false, message: "Kode batch ini sudah kedaluwarsa. Ulangi chapter dari tahap detect." };
  const url = await presignGet(`${owner}/batches/${batchId}/run.py`, left);
  return { ok: true, code: `import urllib.request as u; exec(u.urlopen("${url}").read().decode("utf-8"))` };
}
