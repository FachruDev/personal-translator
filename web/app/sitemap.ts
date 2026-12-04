import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { contentOwnerId } from "@/lib/dal";
import { sitemapEntries } from "@/lib/queries/series";
import { SITE_URL } from "@/lib/site";

/** Peta situs untuk mesin pencari: beranda, pustaka, setiap komik, dan setiap chapter yang sudah terbit. */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection(); // selalu data terbaru (bukan hasil build)
  const rows = await sitemapEntries(await contentOwnerId());
  const latestBySeries = new Map<string, Date | undefined>();
  for (const r of rows) {
    const prev = latestBySeries.get(r.slug);
    if (r.publishedAt && (!prev || r.publishedAt > prev)) latestBySeries.set(r.slug, r.publishedAt);
    else if (!latestBySeries.has(r.slug)) latestBySeries.set(r.slug, undefined);
  }
  const newest = [...latestBySeries.values()].filter(Boolean).sort((a, b) => b!.getTime() - a!.getTime())[0];
  const enc = encodeURIComponent;
  return [
    { url: `${SITE_URL}/`, lastModified: newest, changeFrequency: "daily", priority: 1 },
    { url: `${SITE_URL}/pustaka`, lastModified: newest, changeFrequency: "daily", priority: 0.8 },
    ...[...latestBySeries].map(([slug, d]) => ({
      url: `${SITE_URL}/seri/${enc(slug)}`,
      lastModified: d,
      changeFrequency: "weekly" as const,
      priority: 0.9,
    })),
    ...rows.map((r) => ({
      url: `${SITE_URL}/baca/${enc(r.slug)}/${r.number}`,
      lastModified: r.publishedAt ?? undefined,
      changeFrequency: "monthly" as const,
      priority: 0.6,
    })),
  ];
}
