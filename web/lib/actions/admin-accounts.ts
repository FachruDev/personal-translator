"use server";

import { randomBytes } from "node:crypto";

import { eq } from "drizzle-orm";
import { refresh } from "next/cache";
import { headers } from "next/headers";
import { z } from "zod";

import { createAccount, USERNAME_RE } from "@/lib/accounts";
import { auth } from "@/lib/auth";
import { requireOwner } from "@/lib/dal";
import { db } from "@/lib/db";
import { user } from "@/lib/db/schema";

/**
 * Akun teman (hanya pemilik). Kata sandi sementara dibuat server, DITAMPILKAN SEKALI ke pemilik untuk diberikan ke
 * temannya, lalu wajib diganti saat login pertama. Tidak disimpan dalam bentuk asli di mana pun.
 */
export type AccountState = { ok: boolean; message: string; tempPassword?: string; username?: string } | null;

function tempPassword(): string {
  return randomBytes(9).toString("base64url"); // 12 karakter acak
}

const createSchema = z.object({
  username: z.string().trim().toLowerCase().regex(USERNAME_RE, "Username 3–30: huruf kecil, angka, titik, garis bawah."),
  name: z.string().trim().min(1).max(60),
});

export async function createReader(_: AccountState, form: FormData): Promise<AccountState> {
  await requireOwner();
  const p = createSchema.safeParse(Object.fromEntries(form));
  if (!p.success) return { ok: false, message: p.error.issues[0]?.message ?? "Data tidak valid." };
  const pw = tempPassword();
  try {
    await createAccount({ username: p.data.username, name: p.data.name, password: pw, role: "reader", mustChangePassword: true });
  } catch (e) {
    return { ok: false, message: e instanceof Error ? e.message : "Gagal membuat akun." };
  }
  refresh();
  return { ok: true, message: "Akun dibuat.", tempPassword: pw, username: p.data.username };
}

async function targetReader(id: string, ownerAuthId: string) {
  const uid = z.string().min(1).max(64).parse(id);
  if (uid === ownerAuthId) throw new Error("Tidak bisa mengubah akun sendiri dari sini.");
  const row = await db.select({ role: user.role }).from(user).where(eq(user.id, uid)).limit(1);
  if (!row[0]) throw new Error("Akun tidak ditemukan.");
  if (row[0].role === "owner") throw new Error("Akun pemilik tidak bisa diubah dari sini.");
  return uid;
}

export async function setBanned(id: string, banned: boolean): Promise<AccountState> {
  const v = await requireOwner();
  try {
    const userId = await targetReader(id, v.authUserId);
    const h = await headers();
    if (banned) await auth.api.banUser({ headers: h, body: { userId, banReason: "dinonaktifkan pemilik" } });
    else await auth.api.unbanUser({ headers: h, body: { userId } });
  } catch (e) {
    return { ok: false, message: e instanceof Error ? e.message : "Gagal." };
  }
  refresh();
  return { ok: true, message: banned ? "Akun dinonaktifkan (sesi aktifnya dicabut)." : "Akun diaktifkan lagi." };
}

export async function resetPassword(id: string): Promise<AccountState> {
  const v = await requireOwner();
  const pw = tempPassword();
  try {
    const userId = await targetReader(id, v.authUserId);
    const h = await headers();
    await auth.api.setUserPassword({ headers: h, body: { userId, newPassword: pw } });
    await auth.api.revokeUserSessions({ headers: h, body: { userId } });
    await db.update(user).set({ mustChangePassword: true, updatedAt: new Date() }).where(eq(user.id, userId));
  } catch (e) {
    return { ok: false, message: e instanceof Error ? e.message : "Gagal." };
  }
  refresh();
  return { ok: true, message: "Kata sandi direset.", tempPassword: pw };
}
