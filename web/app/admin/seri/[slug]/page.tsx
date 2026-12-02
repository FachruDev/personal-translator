import { notFound } from "next/navigation";
import { Suspense } from "react";

import { SeriesForm } from "@/components/admin/series-form";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminSeries } from "@/lib/queries/admin";

async function Edit({ params }: { params: PageProps<"/admin/seri/[slug]">["params"] }) {
  await requireOwner();
  const { slug } = await params;
  const s = await adminSeries(await contentOwnerId(), decodeURIComponent(slug));
  if (!s) notFound();
  return (
    <section className="rounded-xl border border-border bg-surface p-4">
      <SectionTitle>{s.title}</SectionTitle>
      <SeriesForm
        id={s.id}
        title={s.title}
        synopsis={s.synopsis}
        glossary={JSON.stringify(s.glossary, null, 2)}
        hasCustomCover={Boolean(s.coverKey)}
      />
    </section>
  );
}

export default function AdminSeriesEditPage({ params }: PageProps<"/admin/seri/[slug]">) {
  return (
    <Suspense fallback={<SectionSkeleton />}>
      <Edit params={params} />
    </Suspense>
  );
}
