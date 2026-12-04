import type { Metadata } from "next";
import Link from "next/link";

import { LogoMark } from "@/components/brand/logo";
import { buttonClass } from "@/components/ui/field";

export const metadata: Metadata = { title: "Tidak ditemukan", robots: { index: false } };

export default function NotFound() {
  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col items-center justify-center gap-5 px-5 py-20 text-center">
      <LogoMark className="size-12" />
      <div className="space-y-2">
        <p className="text-sm font-medium text-accent-text">404</p>
        <h1 className="text-xl font-semibold tracking-tight">Halaman tidak ditemukan</h1>
        <p className="text-sm text-muted">Komik atau chapter ini belum ada atau belum terbit.</p>
      </div>
      <div className="flex gap-2">
        <Link href="/" className={buttonClass("primary")}>
          Ke beranda
        </Link>
        <Link href="/pustaka" className={buttonClass("secondary")}>
          Pustaka
        </Link>
      </div>
    </main>
  );
}
