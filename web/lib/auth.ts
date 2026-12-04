import "server-only";

import { betterAuth } from "better-auth";
import { drizzleAdapter } from "better-auth/adapters/drizzle";
import { APIError } from "better-auth/api";
import { nextCookies } from "better-auth/next-js";
import { admin, username } from "better-auth/plugins";
import { adminAc, userAc } from "better-auth/plugins/admin/access";
import { eq } from "drizzle-orm";

import { db } from "./db";
import { account, rateLimit, session, user, verification } from "./db/schema";
import { env } from "./env";
import { SITE_NAME } from "./site";

/**
 * Better Auth = satu-satunya sumber kebenaran login, peran (`owner` | `reader`) dan status nonaktif (`banned`).
 * - Tamu boleh membaca tanpa akun; akun hanya untuk favorit & riwayat.
 * - Pendaftaran publik hanya membuat akun `reader` (peran & email tidak bisa diisi dari luar, lihat hook di bawah).
 * - Login dengan username + kata sandi (tanpa email/SMTP). Email diisi placeholder `<username>@users.local`.
 * - "Ingat saya": sesi 60 hari; tanpa centang: cookie sesi browser (sesi DB 1 hari).
 * - Batas percobaan disimpan di database (tetap berlaku di Vercel yang punya banyak instance).
 */
const SESSION_DAYS = 60;

/** Username yang tidak boleh dipakai pendaftar (mirip pengelola/identitas situs). */
const RESERVED = new Set([
  "admin", "administrator", "root", "owner", "pemilik", "kelola", "pengelola", "moderator", "mod", "staff",
  "support", "system", "sistem", "ryuart", "ryuartcomic", "ryuartistry", "official", "resmi",
]);

export function placeholderEmail(uname: string): string {
  return `${uname.toLowerCase()}@users.local`;
}

async function touchLastActive(userId: unknown): Promise<void> {
  if (typeof userId !== "string" || !userId) return;
  await db.update(user).set({ lastActiveAt: new Date() }).where(eq(user.id, userId));
}

export const auth = betterAuth({
  appName: SITE_NAME,
  baseURL: env().BETTER_AUTH_URL,
  secret: env().BETTER_AUTH_SECRET,
  trustedOrigins: [env().BETTER_AUTH_URL],
  database: drizzleAdapter(db, {
    provider: "pg",
    schema: { user, session, account, verification, rateLimit },
  }),
  emailAndPassword: {
    enabled: true,
    disableSignUp: false,
    minPasswordLength: 8,
    maxPasswordLength: 128,
  },
  user: {
    additionalFields: {
      mustChangePassword: { type: "boolean", defaultValue: false, input: false },
      lastActiveAt: { type: "date", required: false, input: false },
    },
  },
  session: {
    expiresIn: 60 * 60 * 24 * SESSION_DAYS,
    updateAge: 60 * 60 * 24, // sesi diperpanjang (dan "terakhir aktif" dicatat) paling sering sekali sehari
  },
  databaseHooks: {
    user: {
      create: {
        // Semua pembuatan akun (daftar publik & pemilik) lewat sini: email selalu placeholder dari username.
        before: async (u, ctx) => {
          const uname = String(u.username ?? "").toLowerCase();
          if (!uname) throw new APIError("BAD_REQUEST", { message: "Username wajib diisi." });
          const name = String(u.name ?? "").trim();
          if (ctx?.path === "/sign-up/email") {
            if (RESERVED.has(uname)) throw new APIError("BAD_REQUEST", { message: "Username ini tidak bisa dipakai." });
            if (name.length < 1 || name.length > 40) {
              throw new APIError("BAD_REQUEST", { message: "Nama tampilan 1–40 karakter." });
            }
            return { data: { ...u, name, email: placeholderEmail(uname), image: null, role: "reader", emailVerified: true } };
          }
          return { data: { ...u, email: placeholderEmail(uname) } };
        },
      },
    },
    session: {
      create: { after: async (s) => touchLastActive(s.userId) },
      update: { after: async (s) => touchLastActive((s as { userId?: unknown }).userId) },
    },
  },
  rateLimit: {
    enabled: true,
    storage: "database",
    window: 60,
    max: 60,
    customRules: {
      "/sign-in/username": { window: 60, max: 5 },
      "/sign-up/email": { window: 60 * 60, max: 5 }, // per IP per jam: cegah pembuatan akun massal
      "/change-password": { window: 60, max: 5 },
      "/is-username-available": { window: 60, max: 20 },
    },
  },
  advanced: {
    useSecureCookies: env().BETTER_AUTH_URL.startsWith("https://"),
    // Vercel mengisi x-forwarded-for dengan IP klien asli (dasar batas percobaan login/daftar)
    ipAddress: { ipAddressHeaders: ["x-forwarded-for"] },
  },
  // Endpoint yang TIDAK dipakai web dimatikan (audit L2): pengelolaan akun hanya lewat Server Action yang
  // memeriksa targetnya (lib/actions/admin-accounts.ts). Reset sandi lewat email tidak ada (tanpa SMTP).
  disabledPaths: [
    "/admin/create-user",
    "/admin/set-role",
    "/admin/remove-user",
    "/admin/impersonate-user",
    "/admin/stop-impersonating",
    "/admin/update-user",
    "/admin/list-users",
    "/admin/list-user-sessions",
    "/admin/revoke-user-session",
    "/admin/has-permission",
    "/admin/set-user-password",
    "/admin/ban-user",
    "/admin/unban-user",
    "/admin/revoke-user-sessions",
    "/sign-in/email",
    "/update-user",
    "/change-email",
    "/delete-user",
    "/request-password-reset",
    "/reset-password",
    "/send-verification-email",
    "/verify-email",
  ],
  plugins: [
    username(),
    admin({
      roles: { owner: adminAc, reader: userAc }, // owner = pengelola, reader = pembaca
      defaultRole: "reader",
      adminRoles: ["owner"],
    }),
    nextCookies(), // harus plugin terakhir
  ],
});

export type Session = typeof auth.$Infer.Session;
