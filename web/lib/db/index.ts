import "server-only";

import { Pool } from "@neondatabase/serverless";
import { drizzle } from "drizzle-orm/neon-serverless";

import { env } from "../env";
import * as schema from "./schema";

/**
 * Koneksi Postgres untuk web: role `pt_web` (hak minimal, lihat db/grants/pt_web.sql), lewat pooler Neon.
 * Driver WebSocket (Pool) dipakai karena Better Auth membutuhkan transaksi.
 */
const globalForDb = globalThis as unknown as { ptPool?: Pool };

function pool(): Pool {
  if (!globalForDb.ptPool) {
    globalForDb.ptPool = new Pool({ connectionString: env().DATABASE_URL, max: 5 });
  }
  return globalForDb.ptPool;
}

export const db = drizzle({ client: pool(), schema });
export type Db = typeof db;
export { schema };
