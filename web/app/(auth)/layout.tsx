import type { Metadata } from "next";
import Link from "next/link";

import { Logo } from "@/components/brand/logo";

export const metadata: Metadata = { robots: { index: false, follow: false } };

/** Halaman akun (masuk, daftar, ganti sandi): kartu tengah sederhana dengan latar gradasi halus. */
export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="relative flex flex-1 flex-col overflow-hidden">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 -top-40 h-[28rem] bg-[radial-gradient(ellipse_at_center,rgba(229,50,63,0.18),transparent_65%)]"
      />
      <header className="relative mx-auto flex w-full max-w-6xl items-center px-5 py-5">
        <Link href="/" aria-label="ryuartcomic — beranda">
          <Logo />
        </Link>
      </header>
      <main className="relative mx-auto flex w-full max-w-[400px] flex-1 flex-col justify-center px-5 pt-4 pb-16">
        {children}
      </main>
    </div>
  );
}
