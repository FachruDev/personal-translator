import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader } from "@/components/admin/page-header";
import { Card, ListSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminChapters, costSummary } from "@/lib/queries/admin";

export const metadata: Metadata = { title: "Biaya" };

const usd = (n: number) => `$${n.toFixed(4)}`;
const GPU_QUOTA_HOURS = 30;

async function Content() {
  await requireOwner();
  const owner = await contentOwnerId();
  const [sum, chapters] = await Promise.all([costSummary(owner), adminChapters(owner, false, 30)]);
  const hours = sum.gpuSecondsLast7d / 3600;
  const pct = Math.min(100, Math.round((hours / GPU_QUOTA_HOURS) * 100));
  const thisMonth = sum.months[0];
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2">
        <Card className="p-4">
          <p className="text-xs font-medium text-subtle">GPU Kaggle 7 hari terakhir</p>
          <p className="mt-1 text-xl font-semibold tracking-tight">
            {hours.toFixed(2)} <span className="text-sm font-normal text-muted">/ ±{GPU_QUOTA_HOURS} jam kuota</span>
          </p>
          <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-surface-3">
            <div className={`h-full rounded-full ${pct > 80 ? "bg-warning" : "bg-accent"}`} style={{ width: `${pct}%` }} />
          </div>
        </Card>
        <Card className="p-4">
          <p className="text-xs font-medium text-subtle">GLM bulan ini{thisMonth ? ` (${thisMonth.month})` : ""}</p>
          <p className="mt-1 text-xl font-semibold tracking-tight">{thisMonth ? usd(thisMonth.cost) : "$0"}</p>
          <p className="mt-0.5 text-xs text-subtle">{thisMonth ? `${thisMonth.requests} permintaan` : "belum ada pemakaian"}</p>
        </Card>
      </div>
      <section>
        <SectionTitle>Per bulan</SectionTitle>
        <div className="overflow-x-auto rounded-2xl border border-border bg-surface">
          <table className="w-full min-w-[520px] text-sm">
            <thead className="border-b border-border text-left text-xs text-subtle">
              <tr>
                <th className="px-4 py-3 font-medium">Bulan</th>
                <th className="px-4 py-3 font-medium">GLM</th>
                <th className="px-4 py-3 font-medium">Permintaan</th>
                <th className="px-4 py-3 font-medium">Token in / out</th>
                <th className="px-4 py-3 font-medium">GPU</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {sum.months.map((m) => (
                <tr key={m.month}>
                  <td className="px-4 py-3">{m.month}</td>
                  <td className="px-4 py-3 font-medium tabular-nums">{usd(m.cost)}</td>
                  <td className="px-4 py-3 tabular-nums">{m.requests}</td>
                  <td className="px-4 py-3 text-xs text-muted tabular-nums">
                    {m.inputTokens.toLocaleString("id-ID")} / {m.outputTokens.toLocaleString("id-ID")}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted tabular-nums">{Math.round(m.gpuSeconds / 60)} mnt</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section>
        <SectionTitle>Per chapter (terbaru)</SectionTitle>
        <ul className="divide-y divide-border overflow-hidden rounded-2xl border border-border bg-surface text-sm">
          {chapters.map((c) => (
            <li key={c.id} className="flex justify-between gap-3 px-4 py-2.5">
              <span className="truncate">
                {c.title} · Ch. {c.number}
              </span>
              <span className="shrink-0 text-muted tabular-nums">{c.cost ? usd(c.cost) : "—"}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

export default function CostPage() {
  return (
    <>
      <PageHeader title="Biaya" description="Pemakaian GLM (berbayar) dan GPU Kaggle (kuota gratis mingguan)." />
      <Suspense fallback={<ListSkeleton />}>
        <Content />
      </Suspense>
    </>
  );
}
