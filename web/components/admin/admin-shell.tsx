"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { Logo } from "@/components/brand/logo";
import { NavLink } from "@/components/shell/nav-link";
import {
  ActivityIcon,
  BookIcon,
  CoinsIcon,
  ExternalIcon,
  LogOutIcon,
  MenuIcon,
  PlusIcon,
  UsersIcon,
  XIcon,
} from "@/components/ui/icons";
import { signOut } from "@/lib/actions/account";

const NAV = [
  { href: "/admin", label: "Status", Icon: ActivityIcon },
  { href: "/admin/tambah", label: "Tambah chapter", Icon: PlusIcon },
  { href: "/admin/seri", label: "Seri", Icon: BookIcon },
  { href: "/admin/akun", label: "Akun", Icon: UsersIcon },
  { href: "/admin/biaya", label: "Biaya", Icon: CoinsIcon },
];

function SidebarBody({ name, username, onNavigate }: { name: string; username: string; onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center gap-2 px-5">
        <Link href="/admin" onClick={onNavigate} aria-label="Panel kelola">
          <Logo />
        </Link>
        <span className="rounded-md border border-border px-1.5 py-0.5 text-[10px] font-semibold tracking-wider text-subtle uppercase">
          Kelola
        </span>
      </div>
      <nav aria-label="Menu kelola" className="flex-1 space-y-0.5 px-3 py-2">
        {NAV.map(({ href, label, Icon }) => (
          <NavLink
            key={href}
            href={href}
            onClick={onNavigate}
            className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-muted transition hover:bg-surface-2 hover:text-foreground"
            activeClassName="!bg-surface-2 !text-foreground font-medium [&_svg]:text-accent-text"
          >
            <Icon size={18} />
            {label}
          </NavLink>
        ))}
      </nav>
      <div className="space-y-1 border-t border-border p-3">
        <Link
          href="/"
          onClick={onNavigate}
          className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-muted transition hover:bg-surface-2 hover:text-foreground"
        >
          <ExternalIcon size={18} /> Lihat situs
        </Link>
        <div className="flex items-center gap-3 rounded-xl px-3 py-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-full bg-surface-3 text-xs font-semibold">
            {(name.trim()[0] ?? "?").toUpperCase()}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{name}</p>
            <p className="truncate text-xs text-subtle">@{username} · pemilik</p>
          </div>
          <form action={signOut}>
            <button
              type="submit"
              aria-label="Keluar"
              title="Keluar"
              className="grid size-8 place-items-center rounded-lg text-subtle transition hover:bg-surface-3 hover:text-danger"
            >
              <LogOutIcon size={16} />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

/**
 * Kerangka panel kelola: sidebar tetap di desktop, laci (drawer) di HP. Hanya tampilan — layout memanggil
 * requireOwner() sebelum merender komponen ini, dan setiap halaman/aksi memeriksa ulang di server.
 */
export function AdminShell({ name, username, children }: { name: string; username: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open]);

  const current = NAV.find((n) => (n.href === "/admin" ? pathname === "/admin" : pathname.startsWith(n.href)));

  return (
    <div className="flex min-h-screen flex-1">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-border bg-surface/60 lg:block">
        <SidebarBody name={name} username={username} />
      </aside>

      {open ? (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu kelola">
          <button type="button" aria-label="Tutup menu" className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 max-w-[85vw] border-r border-border bg-surface shadow-2xl">
            <button
              type="button"
              aria-label="Tutup menu"
              onClick={() => setOpen(false)}
              className="absolute top-4 right-3 grid size-8 place-items-center rounded-lg text-muted hover:bg-surface-2"
            >
              <XIcon size={18} />
            </button>
            <SidebarBody name={name} username={username} onNavigate={() => setOpen(false)} />
          </div>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-border bg-background/85 px-4 backdrop-blur-xl lg:hidden">
          <button
            type="button"
            onClick={() => setOpen(true)}
            aria-label="Buka menu"
            aria-expanded={open}
            className="grid size-9 place-items-center rounded-lg text-muted hover:bg-surface-2 hover:text-foreground"
          >
            <MenuIcon size={20} />
          </button>
          <span className="text-sm font-semibold">{current?.label ?? "Kelola"}</span>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 space-y-8 px-4 py-6 sm:px-8 sm:py-8">{children}</main>
      </div>
    </div>
  );
}
