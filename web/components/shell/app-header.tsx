import Link from "next/link";
import { Suspense } from "react";

import { signOut } from "@/lib/actions/account";
import { getViewer } from "@/lib/dal";

const NAV = [
  { href: "/", label: "Beranda" },
  { href: "/pustaka", label: "Pustaka" },
  { href: "/favorit", label: "Favorit" },
  { href: "/riwayat", label: "Riwayat" },
];

async function UserMenu() {
  const v = await getViewer();
  if (!v) return null;
  return (
    <div className="flex items-center gap-2 text-sm">
      {v.role === "owner" ? (
        <Link href="/admin" className="rounded-md bg-accent/15 px-2.5 py-1 font-medium text-accent hover:bg-accent/25">
          Kelola
        </Link>
      ) : null}
      <details className="relative">
        <summary className="cursor-pointer list-none rounded-md px-2 py-1 text-muted hover:text-foreground">
          {v.name}
        </summary>
        <div className="absolute right-0 z-20 mt-2 w-40 overflow-hidden rounded-lg border border-border bg-surface shadow-lg">
          <Link href="/ganti-sandi" className="block px-3 py-2 hover:bg-surface-2">
            Ganti kata sandi
          </Link>
          <form action={signOut}>
            <button type="submit" className="w-full px-3 py-2 text-left text-danger hover:bg-surface-2">
              Keluar
            </button>
          </form>
        </div>
      </details>
    </div>
  );
}

export function AppHeader() {
  return (
    <header className="sticky top-0 z-10 border-b border-border bg-background/90 backdrop-blur">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 py-3">
        <Link href="/" className="text-sm font-bold tracking-tight">
          <span className="text-accent">PT</span> Baca
        </Link>
        <Suspense fallback={<span className="h-6 w-16" />}>
          <UserMenu />
        </Suspense>
      </div>
      <nav className="mx-auto flex max-w-5xl gap-1 overflow-x-auto px-3 pb-2 text-sm">
        {NAV.map((n) => (
          <Link key={n.href} href={n.href} className="rounded-md px-3 py-1.5 text-muted hover:bg-surface-2 hover:text-foreground">
            {n.label}
          </Link>
        ))}
      </nav>
    </header>
  );
}
