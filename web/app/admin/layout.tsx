import Link from "next/link";

const NAV = [
  { href: "/admin", label: "Status" },
  { href: "/admin/tambah", label: "Tambah" },
  { href: "/admin/seri", label: "Seri" },
  { href: "/admin/akun", label: "Akun" },
  { href: "/admin/biaya", label: "Biaya" },
];

/** Layout hanya tampilan; pemeriksaan peran owner ada di setiap halaman/aksi (requireOwner), bukan di layout. */
export default function AdminLayout({ children }: LayoutProps<"/admin">) {
  return (
    <>
      <header className="sticky top-0 z-10 border-b border-border bg-background/90 backdrop-blur">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <p className="text-sm font-bold">
            <span className="text-accent">PT</span> Kelola
          </p>
          <Link href="/" className="text-sm text-muted hover:text-foreground">
            ← Ke area baca
          </Link>
        </div>
        <nav className="mx-auto flex max-w-5xl gap-1 overflow-x-auto px-3 pb-2 text-sm">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} className="rounded-md px-3 py-1.5 text-muted hover:bg-surface-2 hover:text-foreground">
              {n.label}
            </Link>
          ))}
        </nav>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 space-y-6 px-4 py-6">{children}</main>
    </>
  );
}
