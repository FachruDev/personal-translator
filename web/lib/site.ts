/**
 * Identitas & alamat publik situs (aman diimpor dari mana saja: tidak memuat secret).
 * SITE_URL dipakai metadata (canonical, Open Graph), sitemap, dan robots.
 */
export const SITE_NAME = "ryuartcomic";
export const SITE_TAGLINE = "Baca komik terjemahan bahasa Indonesia";
export const SITE_DESCRIPTION =
  "ryuartcomic — baca webtoon dan manhwa terjemahan bahasa Indonesia gratis, langsung di browser tanpa iklan.";

export const SITE_URL = (() => {
  const raw =
    process.env.NEXT_PUBLIC_SITE_URL ||
    process.env.BETTER_AUTH_URL ||
    (process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : "") ||
    "http://localhost:3000";
  return raw.replace(/\/+$/, "");
})();

/** Catatan terjemahan AI yang tampil di halaman komik & pembaca. */
export const AI_NOTICE =
  "Diterjemahkan dengan bantuan AI, jadi mungkin masih ada salah ketik atau kalimat yang kurang pas. Selamat membaca!";

/** Pembaca yang tidak masuk selama ini dihapus otomatis (akun pemilik tidak pernah dihapus). */
export const INACTIVE_DAYS = 60;
