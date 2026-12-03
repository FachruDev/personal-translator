import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ReviewGrid } from "@/components/admin/review-grid";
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
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-bold">
            {ch.title} · Ch. {ch.number}
          </h1>
          <p className="text-sm text-muted">{ch.pages.length} halaman hasil collect</p>
        </div>
        <StatusBadge status={ch.status} />
      </div>
      {!editable ? (
        <p className="rounded-lg border border-border p-3 text-sm text-muted">
          Chapter ini tidak sedang menunggu diperiksa, jadi halaman hanya bisa dilihat.{" "}
          <Link href="/admin" className="text-accent">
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
    <section className="space-y-4">
      <Suspense fallback={<SectionSkeleton />}>
        <Review params={params} />
      </Suspense>
    </section>
  );
}
