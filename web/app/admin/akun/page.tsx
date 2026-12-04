import type { Metadata } from "next";
import { Suspense } from "react";

import { AccountActions, CreateReaderForm } from "@/components/admin/account-forms";
import { PageHeader } from "@/components/admin/page-header";
import { formatAgo } from "@/components/library/cards";
import { inputClass } from "@/components/ui/field";
import { SearchIcon } from "@/components/ui/icons";
import { Card, ListSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { requireOwner } from "@/lib/dal";
import { accounts } from "@/lib/queries/admin";
import { INACTIVE_DAYS } from "@/lib/site";

export const metadata: Metadata = { title: "Akun" };

function daysLeft(lastActive: Date): number {
  return Math.max(0, Math.ceil(INACTIVE_DAYS - (Date.now() - lastActive.getTime()) / 86_400_000));
}

function Pill({ tone, children }: { tone: "owner" | "muted" | "bad" | "warn"; children: React.ReactNode }) {
  const cls = {
    owner: "bg-accent/15 text-accent-text",
    muted: "bg-surface-3 text-muted",
    bad: "bg-danger/15 text-danger",
    warn: "bg-warning/15 text-warning",
  }[tone];
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${cls}`}>{children}</span>;
}

async function Content({ searchParams }: { searchParams: PageProps<"/admin/akun">["searchParams"] }) {
  const v = await requireOwner();
  const raw = (await searchParams).q;
  const q = ((Array.isArray(raw) ? raw[0] : raw) ?? "").slice(0, 60);
  const data = await accounts(q);
  return (
    <>
      <div className="grid grid-cols-3 gap-3">
        {[
          ["Pembaca", data.readers],
          ["Aktif 7 hari", data.active7],
          ["Baru 7 hari", data.new7],
        ].map(([label, n]) => (
          <Card key={label} className="p-4">
            <p className="text-xs font-medium text-subtle">{label}</p>
            <p className="mt-1 text-xl font-semibold tracking-tight">{n}</p>
          </Card>
        ))}
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[1fr_340px]">
        <section>
          <SectionTitle description={`Pembaca yang tidak masuk ${INACTIVE_DAYS} hari dihapus otomatis tiap malam. Akun pemilik tidak pernah dihapus.`}>
            Semua akun
          </SectionTitle>
          <form role="search" className="relative mb-3">
            <SearchIcon size={16} className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-subtle" />
            <input name="q" type="search" defaultValue={q} placeholder="Cari username atau nama…" aria-label="Cari akun" maxLength={60} className={`${inputClass} pl-10`} />
          </form>
          {data.list.length ? (
            <ul className="divide-y divide-border overflow-hidden rounded-2xl border border-border bg-surface">
              {data.list.map((a) => {
                const left = daysLeft(a.lastActive);
                return (
                  <li key={a.id} className="space-y-3 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">
                          {a.name} <span className="font-normal text-subtle">@{a.username}</span>
                        </p>
                        <p className="text-xs text-subtle">
                          Aktif {formatAgo(a.lastActive)} · terdaftar {formatAgo(a.createdAt)}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {a.role === "owner" ? <Pill tone="owner">pemilik</Pill> : <Pill tone="muted">pembaca</Pill>}
                        {a.banned ? <Pill tone="bad">nonaktif</Pill> : null}
                        {a.mustChangePassword ? <Pill tone="warn">belum ganti sandi</Pill> : null}
                        {a.role !== "owner" && left <= 14 ? <Pill tone="warn">dihapus {left ? `${left} hari lagi` : "malam ini"}</Pill> : null}
                      </div>
                    </div>
                    {a.role !== "owner" && a.id !== v.authUserId ? <AccountActions id={a.id} banned={a.banned} /> : null}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="rounded-2xl border border-dashed border-border p-6 text-center text-sm text-muted">
              {q ? `Tidak ada akun “${q}”.` : "Belum ada akun."}
            </p>
          )}
          {data.total > data.list.length ? (
            <p className="mt-2 text-xs text-subtle">
              Menampilkan {data.list.length} dari {data.total} akun. Gunakan pencarian untuk akun lain.
            </p>
          ) : null}
        </section>
        <Card className="p-5">
          <h2 className="text-base font-semibold">Buat akun teman</h2>
          <p className="mt-1 mb-4 text-sm text-muted">
            Pembaca juga bisa daftar sendiri. Dari sini kamu membuat akun dengan kata sandi sementara.
          </p>
          <CreateReaderForm />
        </Card>
      </div>
    </>
  );
}

export default function AccountsPage({ searchParams }: PageProps<"/admin/akun">) {
  return (
    <>
      <PageHeader title="Akun" description="Kelola akun pembaca: nonaktifkan, reset kata sandi, atau buat akun baru." />
      <Suspense fallback={<ListSkeleton />}>
        <Content searchParams={searchParams} />
      </Suspense>
    </>
  );
}
