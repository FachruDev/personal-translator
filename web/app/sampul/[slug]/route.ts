import { GetObjectCommand } from "@aws-sdk/client-s3";

import { contentOwnerId } from "@/lib/dal";
import { seriesCoverKey } from "@/lib/queries/series";
import { decodeSlug } from "@/lib/slug";
import { s3Bucket, s3Client } from "@/lib/storage";

/**
 * Sampul seri dengan URL tetap untuk pratinjau tautan (Open Graph: WhatsApp, Telegram, Google). Hanya seri yang
 * punya chapter terbit; isi disajikan dari bucket privat dan disimpan CDN Vercel sehari.
 */
const TYPES = new Set(["image/webp", "image/jpeg", "image/png"]);

export async function GET(_req: Request, ctx: { params: Promise<{ slug: string }> }) {
  const slug = decodeSlug((await ctx.params).slug);
  const key = slug ? await seriesCoverKey(await contentOwnerId(), slug) : null;
  if (!key) return new Response("Not found", { status: 404 });
  const obj = await s3Client().send(new GetObjectCommand({ Bucket: s3Bucket(), Key: key }));
  const type = obj.ContentType && TYPES.has(obj.ContentType) ? obj.ContentType : "image/webp";
  if (!obj.Body) return new Response("Not found", { status: 404 });
  return new Response(obj.Body.transformToWebStream(), {
    headers: {
      "Content-Type": type,
      "Cache-Control": "public, max-age=3600, s-maxage=86400, stale-while-revalidate=604800",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
