import "server-only";

import { GetObjectCommand, PutObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";

import { env } from "./env";

/**
 * Neon Object Storage (bucket privat). Bucket tidak pernah dibuka publik: web membuat URL presigned berumur pendek
 * hanya untuk halaman chapter yang SUDAH TERBIT (tamu boleh membaca). Unggahan besar (zip, sampul) langsung dari
 * browser lewat URL presigned PUT (hanya pemilik).
 */
let client: S3Client | null = null;

function s3(): S3Client {
  if (!client) {
    const e = env();
    client = new S3Client({
      endpoint: e.S3_ENDPOINT,
      region: e.S3_REGION,
      forcePathStyle: true, // terbukti di spike fase 0
      // jangan sisipkan checksum default ke URL presigned (nilainya untuk body kosong)
      requestChecksumCalculation: "WHEN_REQUIRED",
      credentials: { accessKeyId: e.S3_ACCESS_KEY_ID, secretAccessKey: e.S3_SECRET_ACCESS_KEY },
    });
  }
  return client;
}

export function s3Client(): S3Client {
  return s3();
}

export function s3Bucket(): string {
  return env().S3_BUCKET;
}

export const IMAGE_URL_TTL = 60 * 60; // gambar: minimal 1 jam berlaku sejak halaman dibuat
const SIGN_WINDOW = 30 * 60; // detik

/** URL baca dengan masa berlaku persis `expiresIn` (kode GPU, berkas kontrol). */
export function presignGet(key: string, expiresIn = IMAGE_URL_TTL): Promise<string> {
  return getSignedUrl(s3(), new GetObjectCommand({ Bucket: env().S3_BUCKET, Key: key }), { expiresIn });
}

/**
 * URL gambar halaman/sampul. Waktu tanda tangan dibulatkan ke jendela 30 menit sehingga URL gambar yang sama tidak
 * berubah selama jendela itu: browser memakai cache saat pembaca bolak-balik halaman. Masa berlaku ditambah satu
 * jendela agar setiap URL tetap berlaku minimal IMAGE_URL_TTL sejak dibuat.
 */
export function presignImage(key: string): Promise<string> {
  const now = Math.floor(Date.now() / 1000);
  const signingDate = new Date((now - (now % SIGN_WINDOW)) * 1000);
  return getSignedUrl(s3(), new GetObjectCommand({ Bucket: env().S3_BUCKET, Key: key }), {
    expiresIn: IMAGE_URL_TTL + SIGN_WINDOW,
    signingDate,
  });
}

/** URL unggah sekali pakai; ukuran (Content-Length) ikut ditandatangani sehingga berkas yang lebih besar ditolak. */
export function presignPut(key: string, contentType: string, size: number, expiresIn = 10 * 60): Promise<string> {
  const cmd = new PutObjectCommand({ Bucket: env().S3_BUCKET, Key: key, ContentType: contentType, ContentLength: size });
  return getSignedUrl(s3(), cmd, { expiresIn, signableHeaders: new Set(["content-length", "content-type"]) });
}

export async function putSmall(key: string, body: string, contentType = "text/plain"): Promise<void> {
  await s3().send(new PutObjectCommand({ Bucket: env().S3_BUCKET, Key: key, Body: body, ContentType: contentType }));
}

/** Bangunkan worker di PC (dicek tiap ±30 dtk saat menganggur; desain web §6.2 no. 5). */
export async function wakeWorker(ownerId: string): Promise<void> {
  await putSmall(`${ownerId}/control/wake`, new Date().toISOString());
}
