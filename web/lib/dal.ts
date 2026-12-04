import "server-only";

import { eq, sql } from "drizzle-orm";
import { headers } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { cache } from "react";

import { auth } from "./auth";
import { db } from "./db";
import { users } from "./db/schema";
import { env } from "./env";

/**
 * Lapisan akses data (DAL): SATU-SATUNYA tempat sesi dibaca. Dipanggil di setiap halaman, komponen data, dan
 * Server Action (proxy.ts hanya cek cookie optimistis). Mengembalikan DTO sempit, bukan objek sesi mentah.
 */
export type Viewer = {
  authUserId: string;
  userId: string; // users.id engine (progres, favorit)
  name: string;
  username: string;
  role: "owner" | "reader";
  mustChangePassword: boolean;
};

export const getViewer = cache(async (): Promise<Viewer | null> => {
  const s = await auth.api.getSession({ headers: await headers() });
  if (!s || s.user.banned) return null;
  const u = s.user as typeof s.user & { username?: string | null; role?: string | null; mustChangePassword?: boolean };
  return {
    authUserId: u.id,
    userId: await engineUserId(u.id, u.name),
    name: u.name,
    username: u.username ?? u.name,
    role: u.role === "owner" ? "owner" : "reader",
    mustChangePassword: Boolean(u.mustChangePassword),
  };
});

/** Baris `users` engine untuk akun login; dibuat otomatis untuk pembaca (pemilik sudah dihubungkan saat setup). */
async function engineUserId(authUserId: string, name: string): Promise<string> {
  const found = await db.select({ id: users.id }).from(users).where(eq(users.authUserId, authUserId)).limit(1);
  if (found[0]) return found[0].id;
  // SQL eksplisit: role pt_web hanya boleh INSERT kolom (name, auth_user_id, email) — lihat db/grants/pt_web.sql
  const created = await db.execute(
    sql`insert into users (name, auth_user_id) values (${name}, ${authUserId})
        on conflict (auth_user_id) do nothing returning id`,
  );
  if (created.rows[0]) return String(created.rows[0].id);
  const again = await db.select({ id: users.id }).from(users).where(eq(users.authUserId, authUserId)).limit(1);
  return again[0].id;
}

/**
 * Pembaca opsional (tamu = null). Akun yang masih memakai kata sandi sementara diarahkan ganti sandi dulu,
 * supaya kata sandi dari pemilik tidak dipakai terus.
 */
export async function getReader(): Promise<Viewer | null> {
  const v = await getViewer();
  if (v?.mustChangePassword) redirect("/ganti-sandi");
  return v;
}

/** Halaman/aksi yang butuh login. Akun baru wajib ganti kata sandi sementara dulu. */
export async function requireViewer(opts: { allowPasswordChange?: boolean; next?: string } = {}): Promise<Viewer> {
  const v = await getViewer();
  if (!v) redirect(opts.next ? `/login?next=${encodeURIComponent(opts.next)}` : "/login");
  if (v.mustChangePassword && !opts.allowPasswordChange) redirect("/ganti-sandi");
  return v;
}

/**
 * Area pengelola: peran owner dicek DI SERVER di setiap halaman & Server Action (bukan sekadar menyembunyikan menu).
 * Bukan pemilik -> 404 (tidak mengakui keberadaan area kelola).
 */
export async function requireOwner(): Promise<Viewer> {
  const v = await requireViewer({ next: "/admin" });
  if (v.role !== "owner") notFound();
  return v;
}

/** Pemilik semua konten (series.owner_id). Semua pembaca melihat library pemilik. */
export const contentOwnerId = cache(async (): Promise<string> => {
  const row = await db.select({ id: users.id }).from(users).where(eq(users.email, env().PT_OWNER_EMAIL)).limit(1);
  if (!row[0]) throw new Error("Pemilik konten belum ada (jalankan `pt init` di engine).");
  return row[0].id;
});

/** Boleh melihat seri privat (series.is_private)? Hanya pemilik; tamu & pembaca tidak. */
export const canSeePrivate = cache(async (): Promise<boolean> => (await getViewer())?.role === "owner");
