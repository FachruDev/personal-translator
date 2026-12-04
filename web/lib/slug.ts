/**
 * Slug seri dari URL. Nilainya hanya dipakai sebagai parameter SQL (aman), jadi cukup ditolak bila rusak,
 * terlalu panjang, atau berisi karakter kontrol/garis miring.
 */
export function decodeSlug(raw: string): string | null {
  let s: string;
  try {
    s = decodeURIComponent(raw);
  } catch {
    return null;
  }
  return s.length >= 1 && s.length <= 200 && !/[\u0000-\u001f\u007f/\\]/.test(s) ? s : null;
}
