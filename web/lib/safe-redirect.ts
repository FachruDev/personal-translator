/**
 * Tujuan setelah login: hanya path internal. Menolak karakter kontrol & backslash (browser membuang tab/newline,
 * sehingga "/\t/evil.com" menjadi "//evil.com"), lalu memastikan hasil parse URL tetap di origin sendiri.
 */
export function safeNext(next: string | null | undefined, fallback = "/"): string {
  if (!next || !next.startsWith("/") || /[\u0000-\u001f\u007f\\]/.test(next)) return fallback;
  let u: URL;
  try {
    u = new URL(next, "http://local.invalid");
  } catch {
    return fallback;
  }
  if (u.origin !== "http://local.invalid") return fallback;
  const path = u.pathname + u.search + u.hash;
  if (path.startsWith("//") || path.startsWith("/login") || path.startsWith("/daftar") || path.startsWith("/api/")) {
    return fallback;
  }
  return path;
}
