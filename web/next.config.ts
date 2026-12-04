import type { NextConfig } from "next";

/**
 * Header keamanan (audit web M2). CSP statis (tanpa nonce) agar shell halaman tetap bisa di-prerender:
 * gambar & unggahan hanya ke endpoint storage Neon; halaman tidak boleh dibingkai situs lain.
 * Next butuh skrip inline untuk hidrasi, jadi script-src memakai 'unsafe-inline' (+ 'unsafe-eval' di dev).
 * Cloudflare Turnstile (verifikasi bot di login & daftar) butuh skrip + iframe dari challenges.cloudflare.com saja.
 */
const TURNSTILE = "https://challenges.cloudflare.com";
const storageOrigin = (() => {
  try {
    return new URL(process.env.S3_ENDPOINT ?? "").origin;
  } catch {
    return "";
  }
})();
const isDev = process.env.NODE_ENV !== "production";

const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline' ${TURNSTILE}${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  `img-src 'self' data: blob: ${storageOrigin}`.trim(),
  `connect-src 'self' ${TURNSTILE} ${storageOrigin}${isDev ? " ws:" : ""}`.trim(),
  `frame-src ${TURNSTILE}`,
  "font-src 'self' data:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const PRIVATE_PATHS = [
  "/admin",
  "/admin/:path*",
  "/api/:path*",
  "/login",
  "/daftar",
  "/ganti-sandi",
  "/favorit",
  "/riwayat",
];

/**
 * Domain lama Vercel dialihkan permanen ke domain utama (login & Turnstile hanya sah di domain utama).
 * Dilakukan di sini, bukan di pengaturan domain Vercel, agar /api/cron/ tetap terlayani: Vercel memanggil cron
 * lewat URL *.vercel.app dan cron tidak mengikuti redirect.
 */
const CANONICAL_HOST = "ryuartcomic.ryuartistry.com";
const LEGACY_HOST = "personal-translator.vercel.app";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async redirects() {
    return [
      {
        source: "/:path((?!api/cron/).*)",
        has: [{ type: "host", value: LEGACY_HOST }],
        destination: `https://${CANONICAL_HOST}/:path`,
        permanent: true,
      },
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }]),
        ],
      },
      // area baca boleh diindeks; area pribadi & API tidak (lapisan kedua selain metadata robots di halamannya)
      ...PRIVATE_PATHS.map((source) => ({
        source,
        headers: [{ key: "X-Robots-Tag", value: "noindex, nofollow" }],
      })),
    ];
  },
};

export default nextConfig;
