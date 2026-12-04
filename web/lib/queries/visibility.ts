import "server-only";

import { sql } from "drizzle-orm";

/**
 * Seri privat (series.is_private, migrasi 0006) hanya terlihat oleh pemilik konten. Setiap kueri area baca
 * menyisipkan fragmen ini untuk alias `s` (tabel series). Default menutup: hanya `true` dari `canSeePrivate()`
 * yang membuka seri privat; sitemap, sampul Open Graph, dan metadata SEO tidak pernah membukanya.
 */
export function visibleSeries(showPrivate: boolean) {
  return showPrivate ? sql`` : sql`and not s.is_private`;
}
