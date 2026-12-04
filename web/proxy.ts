import { getSessionCookie } from "better-auth/cookies";
import { type NextRequest, NextResponse } from "next/server";

/**
 * Tamu boleh membaca tanpa akun. Proxy hanya cek OPTIMISTIS (keberadaan cookie sesi) untuk area yang wajib login,
 * agar tamu langsung diarahkan ke /login. Pemeriksaan sesungguhnya (sesi valid, akun aktif, peran owner) tetap ada
 * di lib/dal.ts pada setiap halaman dan Server Action — proxy bukan pagar keamanan satu-satunya.
 */
const PRIVATE = ["/admin", "/ganti-sandi"];

export function proxy(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (!PRIVATE.some((p) => pathname === p || pathname.startsWith(`${p}/`))) return NextResponse.next();
  if (!getSessionCookie(req)) {
    const url = new URL("/login", req.url);
    url.searchParams.set("next", pathname + search);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/admin/:path*", "/ganti-sandi"],
};
