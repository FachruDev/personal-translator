import type { Metadata } from "next";
import { Suspense } from "react";

import { AccountActions, CreateReaderForm } from "@/components/admin/account-forms";
import { formatAgo } from "@/components/library/cards";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { requireOwner } from "@/lib/dal";
import { accounts } from "@/lib/queries/admin";

export const metadata: Metadata = { title: "Akun" };

async function Content() {
  const v = await requireOwner();
  const list = await accounts();
  return (
    <>
      <section className="rounded-xl border border-border bg-surface p-4">
        <SectionTitle>Buat akun teman</SectionTitle>
        <CreateReaderForm />
      </section>
      <section>
        <SectionTitle>Semua akun</SectionTitle>
        <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface">
          {list.map((a) => (
            <li key={a.id} className="space-y-2 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium">
                  {a.name} <span className="text-muted">@{a.username}</span>
                </p>
                <span className="text-xs text-muted">
                  {a.role === "owner" ? "pemilik" : "pembaca"}
                  {a.banned ? " · nonaktif" : ""}
                  {a.mustChangePassword ? " · belum ganti sandi" : ""}
                  {a.lastSeen ? ` · aktif ${formatAgo(a.lastSeen)}` : ""}
                </span>
              </div>
              {a.role !== "owner" && a.id !== v.authUserId ? <AccountActions id={a.id} banned={a.banned} /> : null}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

export default function AccountsPage() {
  return (
    <Suspense fallback={<SectionSkeleton />}>
      <Content />
    </Suspense>
  );
}
