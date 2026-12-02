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
  BETTER_AUTH_URL: z.string().url(),
  PT_OWNER_EMAIL: z.string().default("owner@localhost"),
});

export type Env = z.infer<typeof schema>;

let cached: Env | null = null;

export function env(): Env {
  if (!cached) {
    const parsed = schema.safeParse(process.env);
    if (!parsed.success) {
      // hanya nama variabel yang dilaporkan, tidak pernah nilainya
      const names = parsed.error.issues.map((i) => i.path.join(".")).join(", ");
      throw new Error(`Variabel lingkungan tidak lengkap/valid: ${names}`);
    }
    cached = parsed.data;
  }
  return cached;
}
