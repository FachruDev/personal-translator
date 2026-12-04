import type { MetadataRoute } from "next";

import { SITE_URL } from "@/lib/site";

/** Area baca boleh dirayapi; area pribadi & API tidak. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      disallow: ["/admin", "/api/", "/login", "/daftar", "/ganti-sandi", "/favorit", "/riwayat"],
    },
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
