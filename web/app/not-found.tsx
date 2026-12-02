import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col items-center justify-center gap-4 px-5 py-16 text-center">
      <p className="text-5xl font-bold text-accent">404</p>
      <h1 className="text-lg font-semibold">Halaman tidak ditemukan</h1>
      <p className="text-sm text-muted">Seri atau chapter ini belum ada atau belum terbit.</p>
      <Link href="/" className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-accent-foreground">
        Ke beranda
      </Link>
    </main>
  );
}
