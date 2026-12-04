import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ReviewGrid } from "@/components/admin/review-grid";
import { PageHeader } from "@/components/admin/page-header";
import { StatusBadge } from "@/components/admin/status-badge";
import { SectionSkeleton } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { REVIEW_STATUS, reviewChapter } from "@/lib/queries/review";

export const metadata: Metadata = { title: "Periksa gambar" };

async function Review({ params }: { params: PageProps<"/admin/periksa/[id]">["params"] }) {
  await requireOwner();
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/i.test(id)) notFound();
  const ch = await reviewChapter(await contentOwnerId(), id);
  if (!ch) notFound();
  const editable = ch.status === REVIEW_STATUS;
  return (
    <>
      <PageHeader
        title={`${ch.title} · Ch. ${ch.number}`}
        description={`${ch.pages.length} halaman hasil collect`}
        actions={<StatusBadge status={ch.status} />}
      />
      {!editable ? (
        <p className="rounded-xl border border-border bg-surface p-3.5 text-sm text-muted">
          Chapter ini tidak sedang menunggu diperiksa, jadi halaman hanya bisa dilihat.{" "}
          <Link href="/admin" className="text-accent-text hover:underline">
            Kembali ke Status
          </Link>
        </p>
      ) : null}
      <ReviewGrid chapterId={ch.id} pages={ch.pages} editable={editable} />
    </>
  );
}

export default function ReviewPage({ params }: PageProps<"/admin/periksa/[id]">) {
  return (
    <section className="space-y-6">
      <Suspense fallback={<SectionSkeleton />}>
        <Review params={params} />
      </Suspense>
    </section>
  );
}
