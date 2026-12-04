import type { Metadata } from "next";
import { Suspense } from "react";

import { AdminShell } from "@/components/admin/admin-shell";
import { requireOwner } from "@/lib/dal";

export const metadata: Metadata = {
  title: { default: "Kelola", template: "%s · Kelola ryuartcomic" },
  robots: { index: false, follow: false },
};

/**
 * Gerbang pertama area kelola: kerangka (sidebar) baru dirender SETELAH peran owner diverifikasi di server.
 * Bukan pemilik -> 404; tanpa sesi -> /login. Setiap halaman dan Server Action tetap memanggil requireOwner()
 * sendiri (pertahanan berlapis), karena layout tidak dirender ulang di setiap navigasi.
 */
async function OwnerGate({ children }: { children: React.ReactNode }) {
  const v = await requireOwner();
  return (
    <AdminShell name={v.name} username={v.username}>
      {children}
    </AdminShell>
  );
}

export default function AdminLayout({ children }: LayoutProps<"/admin">) {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen flex-1 items-center justify-center">
          <span className="size-6 animate-spin rounded-full border-2 border-border-strong border-t-accent" aria-label="Memuat" />
        </div>
      }
    >
      <OwnerGate>{children}</OwnerGate>
    </Suspense>
  );
}
