"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { KeyIcon, LogOutIcon, ShieldIcon } from "@/components/ui/icons";
import { signOut } from "@/lib/actions/account";

/** Menu akun (avatar inisial). Tombol "Kelola" hanya tampilan — akses kelola tetap diperiksa di server. */
export function UserMenu({ name, username, isOwner }: { name: string; username: string; isOwner: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const initial = (name.trim()[0] ?? "?").toUpperCase();
  const item = "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition hover:bg-surface-2";

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={`Menu akun ${name}`}
        className="grid size-9 place-items-center rounded-full border border-border bg-surface-2 text-sm font-semibold transition hover:border-border-strong"
      >
        {initial}
      </button>
      {open ? (
        <div
          role="menu"
          className="absolute right-0 z-40 mt-2 w-60 origin-top-right rounded-2xl border border-border bg-surface p-1.5 shadow-2xl shadow-black/50"
        >
          <div className="px-2.5 pt-2 pb-2.5">
            <p className="truncate text-sm font-medium">{name}</p>
            <p className="truncate text-xs text-subtle">@{username}</p>
          </div>
          <div className="my-1 h-px bg-border" />
          {isOwner ? (
            <Link href="/admin" role="menuitem" className={`${item} text-accent-text`} onClick={() => setOpen(false)}>
              <ShieldIcon size={16} /> Panel kelola
            </Link>
          ) : null}
          <Link href="/ganti-sandi" role="menuitem" className={item} onClick={() => setOpen(false)}>
            <KeyIcon size={16} className="text-muted" /> Ganti kata sandi
          </Link>
          <form action={signOut}>
            <button type="submit" role="menuitem" className={`${item} text-danger`}>
              <LogOutIcon size={16} /> Keluar
            </button>
          </form>
        </div>
      ) : null}
    </div>
  );
}
