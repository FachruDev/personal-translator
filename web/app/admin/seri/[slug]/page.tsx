import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { PageHeader } from "@/components/admin/page-header";
import { SeriesForm } from "@/components/admin/series-form";
import { buttonClass } from "@/components/ui/field";
import { ExternalIcon } from "@/components/ui/icons";
import { Card, Skeleton } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminSeries } from "@/lib/queries/admin";
import { decodeSlug } from "@/lib/slug";

async function Edit({ params }: { params: PageProps<"/admin/seri/[slug]">["params"] }) {
  await requireOwner();
  const slug = decodeSlug((await params).slug);
  if (!slug) notFound();
  const s = await adminSeries(await contentOwnerId(), slug);
  if (!s) notFound();
  return (
    <>
      <PageHeader
        title={s.title}
        description={`/${s.slug}`}
        actions={
          <Link href={`/seri/${s.slug}`} className={buttonClass("secondary")}>
            <ExternalIcon size={16} /> Lihat di situs
          </Link>
        }
      />
      <Card className="max-w-3xl p-5">
        <SeriesForm
          id={s.id}
          title={s.title}
          synopsis={s.synopsis}
          glossary={JSON.stringify(s.glossary, null, 2)}
          hasCustomCover={Boolean(s.coverKey)}
          isPrivate={s.isPrivate}
        />
      </Card>
    </>
  );
}

export default function AdminSeriesEditPage({ params }: PageProps<"/admin/seri/[slug]">) {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Edit params={params} />
    </Suspense>
  );
}
