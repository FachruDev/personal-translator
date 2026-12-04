import Link from "next/link";
import { Suspense } from "react";

import { Logo } from "@/components/brand/logo";
import { buttonClass } from "@/components/ui/field";
import { SearchIcon } from "@/components/ui/icons";
import { getViewer } from "@/lib/dal";

import { NavLink } from "./nav-link";
import { UserMenu } from "./user-menu";

export const READER_NAV = [
  { href: "/", label: "Beranda" },
  { href: "/pustaka", label: "Pustaka" },
  { href: "/favorit", label: "Favorit" },
  { href: "/riwayat", label: "Riwayat" },
];

async function Account() {
  const v = await getViewer();
  if (!v) {
    return (
      <div className="flex items-center gap-1.5">
        <Link href="/login" className={buttonClass("ghost", "sm", "hidden sm:inline-flex")}>
          Masuk
        </Link>
        <Link href="/daftar" className={buttonClass("primary", "sm")}>
          Daftar
        </Link>
      </div>
    );
  }
  return <UserMenu name={v.name} username={v.username} isOwner={v.role === "owner"} />;
}

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-border/70 bg-background/80 backdrop-blur-xl">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-4 sm:px-6">
        <Link href="/" aria-label="ryuartcomic — beranda" className="shrink-0">
          <Logo />
        </Link>
        <nav aria-label="Navigasi utama" className="hidden items-center gap-1 md:flex">
          {READER_NAV.map((n) => (
            <NavLink
              key={n.href}
              href={n.href}
              className="rounded-lg px-3 py-1.5 text-sm text-muted transition hover:text-foreground"
              activeClassName="!text-foreground bg-surface-2"
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <form action="/pustaka" role="search" className="relative hidden sm:block">
            <SearchIcon size={16} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-subtle" />
            <input
              name="q"
              type="search"
              placeholder="Cari komik…"
              aria-label="Cari komik"
              maxLength={100}
              className="h-9 w-44 rounded-lg border border-border bg-surface pr-3 pl-9 text-sm outline-none transition placeholder:text-subtle focus:w-60 focus:border-border-strong lg:w-56"
            />
          </form>
          <Link href="/pustaka" aria-label="Cari komik" className={buttonClass("ghost", "sm", "size-9 px-0 sm:hidden")}>
            <SearchIcon size={18} />
          </Link>
          <Suspense fallback={<span className="h-8 w-20 animate-pulse rounded-lg bg-surface-2" />}>
            <Account />
          </Suspense>
        </div>
      </div>
    </header>
  );
}
