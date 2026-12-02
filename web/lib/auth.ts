import "server-only";

import { betterAuth } from "better-auth";
import { drizzleAdapter } from "better-auth/adapters/drizzle";
import { nextCookies } from "better-auth/next-js";
import { admin, username } from "better-auth/plugins";
import { adminAc, userAc } from "better-auth/plugins/admin/access";

import { db } from "./db";
import { account, rateLimit, session, user, verification } from "./db/schema";
import { env } from "./env";

/**
 * Better Auth = satu-satunya sumber kebenaran login, peran (`owner` | `reader`) dan status nonaktif (`banned`).
 * - Tidak ada pendaftaran publik: akun dibuat pemilik (area pengelola / skrip create-owner).
 * - Login dengan username + kata sandi (tanpa email/SMTP). Email diisi placeholder `<username>@users.local`.
 * - Batas percobaan login disimpan di database (tetap berlaku di Vercel yang punya banyak instance).
 */
export const auth = betterAuth({
  appName: "Personal Translator",
  baseURL: env().BETTER_AUTH_URL,
  secret: env().BETTER_AUTH_SECRET,
  trustedOrigins: [env().BETTER_AUTH_URL],
  database: drizzleAdapter(db, {
    provider: "pg",
    schema: { user, session, account, verification, rateLimit },
  }),
  emailAndPassword: {
    enabled: true,
    disableSignUp: true,
    minPasswordLength: 8,
    maxPasswordLength: 128,
  },
  user: {
    additionalFields: {
      mustChangePassword: { type: "boolean", defaultValue: false, input: false },
    },
  },
  session: {
    expiresIn: 60 * 60 * 24 * 30, // 30 hari
    updateAge: 60 * 60 * 24,
  },
  rateLimit: {
    enabled: true,
    storage: "database",
    window: 60,
    max: 60,
    customRules: {
      "/sign-in/username": { window: 60, max: 5 },
      "/change-password": { window: 60, max: 5 },
    },
  },
  advanced: {
    useSecureCookies: env().BETTER_AUTH_URL.startsWith("https://"),
    // Vercel mengisi x-forwarded-for dengan IP klien asli (dasar batas percobaan login)
    ipAddress: { ipAddressHeaders: ["x-forwarded-for"] },
  },
  // Endpoint admin Better Auth yang TIDAK dipakai web dimatikan (audit L2): pengelolaan akun hanya lewat
  // Server Action yang memeriksa targetnya (lib/actions/admin-accounts.ts).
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
    "/update-user",
    "/change-email",
    "/delete-user",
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

export function placeholderEmail(uname: string): string {
  return `${uname.toLowerCase()}@users.local`;
}
