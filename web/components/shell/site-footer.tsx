import Link from "next/link";

import { LogoMark } from "@/components/brand/logo";
import { SITE_NAME } from "@/lib/site";

export function SiteFooter() {
  return (
    <footer className="mt-16 border-t border-border/70 pb-24 md:pb-0">
      <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-8 text-sm text-subtle sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <div className="flex items-center gap-2.5">
          <LogoMark className="size-5" />
          <span>
            © {SITE_NAME}. Terjemahan penggemar dengan bantuan AI, untuk dibaca gratis.
          </span>
        </div>
        <nav aria-label="Tautan bawah" className="flex gap-4">
          <Link href="/pustaka" className="hover:text-foreground">
            Pustaka
          </Link>
          <Link href="/daftar" className="hover:text-foreground">
            Buat akun
          </Link>
        </nav>
      </div>
    </footer>
  );
}
