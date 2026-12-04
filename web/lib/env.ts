import "server-only";

import { z } from "zod";

/**
 * Variabel lingkungan server (divalidasi sekali). Tidak pernah dikirim ke browser: jangan impor dari komponen klien.
 * Lokal: web/.env.local (branch Neon `dev`). Produksi: environment variables Vercel.
 */
const schema = z.object({
  DATABASE_URL: z.string().startsWith("postgres"),
  S3_ENDPOINT: z.string().url(),
  S3_REGION: z.string().default("ap-southeast-1"),
  S3_ACCESS_KEY_ID: z.string().min(1),
  S3_SECRET_ACCESS_KEY: z.string().min(1),
  S3_BUCKET: z.string().default("storage-private"),
  BETTER_AUTH_SECRET: z.string().min(32),
  // lokal: .env.local; Vercel: diambil otomatis dari domain produksi bila tidak diisi
  BETTER_AUTH_URL: z.string().url().optional(),
  PT_OWNER_EMAIL: z.string().default("owner@localhost"),
  // Vercel Cron mengirim `Authorization: Bearer <CRON_SECRET>`; tanpa nilai ini endpoint cron menolak semua panggilan
  CRON_SECRET: z.string().min(32).optional(),
  // Cloudflare Turnstile (verifikasi bot di login & daftar). Kunci situs publik (dipakai browser), kunci rahasia hanya
  // server. Keduanya diisi bersamaan; tanpa keduanya verifikasi mati (mis. lingkungan uji tanpa internet).
  NEXT_PUBLIC_TURNSTILE_SITE_KEY: z.string().min(10).optional(),
  TURNSTILE_SECRET_KEY: z.string().min(10).optional(),
}).refine((e) => Boolean(e.NEXT_PUBLIC_TURNSTILE_SITE_KEY) === Boolean(e.TURNSTILE_SECRET_KEY), {
  message: "NEXT_PUBLIC_TURNSTILE_SITE_KEY dan TURNSTILE_SECRET_KEY harus diisi bersamaan",
  path: ["TURNSTILE_SECRET_KEY"],
});

export type Env = z.infer<typeof schema> & { BETTER_AUTH_URL: string };

let cached: Env | null = null;

export function env(): Env {
  if (!cached) {
    const vercelUrl = process.env.VERCEL_PROJECT_PRODUCTION_URL;
    const parsed = schema.safeParse({
      ...process.env,
      BETTER_AUTH_URL: process.env.BETTER_AUTH_URL || (vercelUrl ? `https://${vercelUrl}` : undefined),
    });
    if (!parsed.success) {
      // hanya nama variabel yang dilaporkan, tidak pernah nilainya
      const names = parsed.error.issues.map((i) => i.path.join(".")).join(", ");
      throw new Error(`Variabel lingkungan tidak lengkap/valid: ${names}`);
    }
    if (!parsed.data.BETTER_AUTH_URL) throw new Error("Variabel lingkungan tidak lengkap/valid: BETTER_AUTH_URL");
    cached = parsed.data as Env;
  }
  return cached;
}
