import type { Metadata } from "next";
import { Suspense } from "react";

import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminChapters, costSummary } from "@/lib/queries/admin";

export const metadata: Metadata = { title: "Biaya" };

const usd = (n: number) => `$${n.toFixed(4)}`;

async function Content() {
  await requireOwner();
  const owner = await contentOwnerId();
  const [sum, chapters] = await Promise.all([costSummary(owner), adminChapters(owner, false, 30)]);
  return (
    <>
      <div className="rounded-xl border border-border p-4">
        <p className="text-xs text-muted">GPU Kaggle 7 hari terakhir (kuota gratis ±30 jam/minggu)</p>
        <p className="text-lg font-bold">{(sum.gpuSecondsLast7d / 3600).toFixed(2)} jam</p>
      </div>
      <section>
        <SectionTitle>Per bulan</SectionTitle>
        <table className="w-full overflow-hidden rounded-xl border border-border text-sm">
          <thead className="bg-surface-2 text-left text-xs text-muted">
            <tr>
              <th className="p-2">Bulan</th>
              <th className="p-2">GLM</th>
              <th className="p-2">Permintaan</th>
              <th className="p-2">Token in/out</th>
              <th className="p-2">GPU</th>
            </tr>
          </thead>
          <tbody>
            {sum.months.map((m) => (
              <tr key={m.month} className="border-t border-border">
                <td className="p-2">{m.month}</td>
                <td className="p-2 font-medium">{usd(m.cost)}</td>
                <td className="p-2">{m.requests}</td>
                <td className="p-2 text-xs">
                  {m.inputTokens.toLocaleString("id-ID")} / {m.outputTokens.toLocaleString("id-ID")}
                </td>
                <td className="p-2 text-xs">{Math.round(m.gpuSeconds / 60)} mnt</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section>
        <SectionTitle>Per chapter (terbaru)</SectionTitle>
        <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface text-sm">
          {chapters.map((c) => (
            <li key={c.id} className="flex justify-between gap-3 px-3 py-2">
              <span>
                {c.title} · Ch. {c.number}
              </span>
              <span className="text-muted">{c.cost ? usd(c.cost) : "—"}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

export default function CostPage() {
  return (
    <Suspense fallback={<SectionSkeleton />}>
      <Content />
    </Suspense>
  );
}
