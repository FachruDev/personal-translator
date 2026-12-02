import type { Metadata } from "next";
import { Suspense } from "react";

import { AddLinksForm } from "@/components/admin/add-links-form";
import { ZipImportForm } from "@/components/admin/zip-import-form";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminSeriesList } from "@/lib/queries/admin";

export const metadata: Metadata = { title: "Tambah chapter" };

async function Forms() {
  await requireOwner();
  const series = await adminSeriesList(await contentOwnerId());
  return (
    <>
      <section className="rounded-xl border border-border bg-surface p-4">
        <SectionTitle>Tempel link</SectionTitle>
        <AddLinksForm />
      </section>
      <section className="rounded-xl border border-border bg-surface p-4">
        <SectionTitle>Impor zip</SectionTitle>
        <p className="mb-3 text-sm text-muted">Untuk situs yang tidak bisa diambil otomatis (unduh manual dulu).</p>
        <ZipImportForm seriesOptions={series.map((s) => s.slug)} />
      </section>
    </>
  );
}

export default function AddPage() {
  return (
    <Suspense fallback={<SectionSkeleton />}>
      <Forms />
    </Suspense>
  );
}
