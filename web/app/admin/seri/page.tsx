import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminSeriesList } from "@/lib/queries/admin";

export const metadata: Metadata = { title: "Seri" };

async function List() {
  await requireOwner();
  const items = await adminSeriesList(await contentOwnerId());
  return (
    <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface">
      {items.map((s) => (
        <li key={s.id}>
          <Link href={`/admin/seri/${s.slug}`} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-surface-2">
            <span className="text-sm font-medium">{s.title}</span>
            <span className="text-xs text-muted">
              {s.chapters} ch. {s.hasSynopsis ? "· sinopsis" : ""} {s.hasCover ? "· sampul" : ""}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export default function AdminSeriesPage() {
  return (
    <section>
      <SectionTitle>Seri</SectionTitle>
      <Suspense fallback={<SectionSkeleton />}>
        <List />
      </Suspense>
    </section>
  );
}
