"use server";

import { and, eq } from "drizzle-orm";
import { refresh } from "next/cache";
import { z } from "zod";

import { contentOwnerId, requireOwner } from "@/lib/dal";
import { db } from "@/lib/db";
import { series } from "@/lib/db/schema";
import { presignPut } from "@/lib/storage";

import type { ActionState } from "./admin-requests";

/** Ubah tampilan seri (semua opsional: default otomatis dari engine). Glosarium mengikuti kunci engine. */
const CATEGORIES = ["speech", "thought", "narration", "title", "sign", "sidenote", "sfx_small", "sfx_large", "credit", "other"] as const;

const glossarySchema = z
  .object({
    names: z.array(z.string().max(100)).max(200).optional(),
    style: z.string().max(2000).optional(),
    terms: z.record(z.string().max(100), z.string().max(200)).optional(),
    notes: z.string().max(4000).optional(),
    translate: z.array(z.enum(CATEGORIES)).optional(),
  })
  .strict();

const seriesSchema = z.object({
  id: z.string().uuid(),
  title: z.string().trim().min(1).max(200),
  synopsis: z.string().trim().max(4000),
  glossary: z.string().max(20000),
  /** Checkbox "Privat": hanya terkirim bila dicentang. */
  isPrivate: z.literal("on").optional(),
});

export async function saveSeries(_: ActionState, form: FormData): Promise<ActionState> {
  await requireOwner();
  const p = seriesSchema.safeParse(Object.fromEntries(form));
  if (!p.success) return { ok: false, message: p.error.issues[0]?.message ?? "Data tidak valid." };
  let glossary: z.infer<typeof glossarySchema>;
  try {
    glossary = glossarySchema.parse(p.data.glossary.trim() ? JSON.parse(p.data.glossary) : {});
  } catch {
    return { ok: false, message: "Glosarium harus JSON dengan kunci: names, style, terms, notes, translate." };
  }
  const owner = await contentOwnerId();
  const res = await db
    .update(series)
    .set({
      title: p.data.title,
      synopsis: p.data.synopsis || null,
      glossary,
      isPrivate: p.data.isPrivate === "on",
      updatedAt: new Date(),
    })
    .where(and(eq(series.id, p.data.id), eq(series.ownerId, owner)))
    .returning({ id: series.id });
  if (!res[0]) return { ok: false, message: "Seri tidak ditemukan." };
  refresh();
  return { ok: true, message: "Tersimpan. Glosarium berlaku untuk chapter yang diterjemahkan berikutnya." };
}

const IMAGE_TYPES = { "image/webp": "webp", "image/jpeg": "jpg", "image/png": "png" } as const;

/** Unggah sampul: URL presigned PUT (langsung ke storage), lalu `setCover` menyimpan kuncinya. */
export async function coverUploadUrl(seriesId: string, contentType: string, size: number) {
  await requireOwner();
  const id = z.string().uuid().parse(seriesId);
  const ext = IMAGE_TYPES[contentType as keyof typeof IMAGE_TYPES];
  if (!ext) throw new Error("Format sampul: WEBP, JPG, atau PNG.");
  z.number().int().min(1).max(10 * 1024 * 1024).parse(size);
  const key = `${await contentOwnerId()}/covers/${id}-${crypto.randomUUID()}.${ext}`;
  return { key, url: await presignPut(key, contentType, size) };
}

export async function setCover(seriesId: string, key: string | null): Promise<ActionState> {
  await requireOwner();
  const id = z.string().uuid().parse(seriesId);
  const owner = await contentOwnerId();
  if (key !== null && !new RegExp(`^${owner}/covers/${id}-[0-9a-f-]{36}\\.(webp|jpg|png)$`).test(key)) {
    return { ok: false, message: "Kunci sampul tidak valid." };
  }
  await db.update(series).set({ coverKey: key, updatedAt: new Date() }).where(and(eq(series.id, id), eq(series.ownerId, owner)));
  refresh();
  return { ok: true, message: key ? "Sampul diganti." : "Sampul kembali otomatis." };
}
