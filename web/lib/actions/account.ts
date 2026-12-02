"use server";

import { eq } from "drizzle-orm";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { z } from "zod";

import { auth } from "@/lib/auth";
import { requireViewer } from "@/lib/dal";
import { db } from "@/lib/db";
import { user } from "@/lib/db/schema";

export type PasswordState = { ok: boolean; message: string } | null;

const schema = z
  .object({
    current: z.string().min(1).max(128),
    next: z.string().min(8, "Kata sandi baru minimal 8 karakter.").max(128),
    confirm: z.string(),
  })
  .refine((d) => d.next === d.confirm, { message: "Konfirmasi kata sandi tidak sama." })
  .refine((d) => d.next !== d.current, { message: "Kata sandi baru harus berbeda." });

/**
 * Ganti kata sandi + hapus tanda "wajib ganti" dalam SATU aksi server: tanda hanya dihapus bila penggantian
 * benar-benar berhasil (audit L1 — sebelumnya tanda bisa dihapus tanpa mengganti kata sandi sementara).
 */
export async function changePassword(_: PasswordState, form: FormData): Promise<PasswordState> {
  const v = await requireViewer({ allowPasswordChange: true });
  const p = schema.safeParse(Object.fromEntries(form));
  if (!p.success) return { ok: false, message: p.error.issues[0]?.message ?? "Data tidak valid." };
  try {
    await auth.api.changePassword({
      headers: await headers(),
      body: { currentPassword: p.data.current, newPassword: p.data.next, revokeOtherSessions: true },
    });
  } catch (e) {
    const status = (e as { statusCode?: number }).statusCode;
    return { ok: false, message: status === 429 ? "Terlalu banyak percobaan. Tunggu sebentar." : "Kata sandi lama salah." };
  }
  await db.update(user).set({ mustChangePassword: false, updatedAt: new Date() }).where(eq(user.id, v.authUserId));
  redirect("/");
}

export async function signOut(): Promise<void> {
  await auth.api.signOut({ headers: await headers() });
  redirect("/login");
}
