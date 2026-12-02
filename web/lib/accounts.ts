import "server-only";

import { eq } from "drizzle-orm";

import { auth, placeholderEmail } from "./auth";
import { db } from "./db";
import { user, users } from "./db/schema";
import { env } from "./env";

/**
 * Membuat akun login (tanpa pendaftaran publik). Dipakai area pengelola (setelah requireOwner) dan skrip setup.
 * Pembaca baru selalu `mustChangePassword` (kata sandi sementara dari pemilik).
 */
export type NewAccount = {
  username: string;
  name: string;
  password: string;
  role: "owner" | "reader";
  mustChangePassword: boolean;
};

export const USERNAME_RE = /^[a-z0-9_.]{3,30}$/;

export async function createAccount(a: NewAccount): Promise<{ authUserId: string }> {
  const uname = a.username.trim().toLowerCase();
  if (!USERNAME_RE.test(uname)) throw new Error("Username 3–30 karakter: huruf kecil, angka, titik, garis bawah.");
  if (a.password.length < 8 || a.password.length > 128) throw new Error("Kata sandi 8–128 karakter.");
  const exists = await db.select({ id: user.id }).from(user).where(eq(user.username, uname)).limit(1);
  if (exists[0]) throw new Error("Username sudah dipakai.");

  const ctx = await auth.$context;
  const hash = await ctx.password.hash(a.password);
  const created = await ctx.internalAdapter.createUser({
    name: a.name.trim() || uname,
    email: placeholderEmail(uname),
    emailVerified: true,
    username: uname,
    displayUsername: a.username.trim(),
    role: a.role,
    mustChangePassword: a.mustChangePassword,
  }, { method: "admin" });
  await ctx.internalAdapter.linkAccount({
    userId: created.id,
    providerId: "credential",
    accountId: created.id,
    password: hash,
  });
  return { authUserId: created.id };
}

/** Hubungkan akun owner ke baris `users` pemilik konten (engine, PT_OWNER_EMAIL). */
export async function linkOwner(authUserId: string): Promise<void> {
  const updated = await db
    .update(users)
    .set({ authUserId })
    .where(eq(users.email, env().PT_OWNER_EMAIL))
    .returning({ id: users.id });
  if (!updated[0]) throw new Error("Baris pemilik konten tidak ditemukan (jalankan `pt init` di engine).");
}
