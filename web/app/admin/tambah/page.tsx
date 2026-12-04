import type { Metadata } from "next";
import { Suspense } from "react";

import { AddLinksForm } from "@/components/admin/add-links-form";
import { PageHeader } from "@/components/admin/page-header";
import { ZipImportForm } from "@/components/admin/zip-import-form";
import { Card, Skeleton } from "@/components/ui/skeleton";
import { contentOwnerId, requireOwner } from "@/lib/dal";
import { adminSeriesList } from "@/lib/queries/admin";

export const metadata: Metadata = { title: "Tambah chapter" };

async function Forms() {
  await requireOwner();
  const series = await adminSeriesList(await contentOwnerId());
  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card className="p-5">
        <h2 className="text-base font-semibold">Tempel link</h2>
        <p className="mt-1 mb-4 text-sm text-muted">Worker mengambil gambar langsung dari situs sumber.</p>
        <AddLinksForm />
      </Card>
      <Card className="p-5">
        <h2 className="text-base font-semibold">Impor zip</h2>
        <p className="mt-1 mb-4 text-sm text-muted">Untuk situs yang tidak bisa diambil otomatis (unduh manual dulu).</p>
        <ZipImportForm seriesOptions={series.map((s) => s.slug)} />
      </Card>
    </div>
  );
}

export default function AddPage() {
  return (
    <>
      <PageHeader title="Tambah chapter" description="Kirim chapter baru ke worker untuk diambil, diterjemahkan, lalu diterbitkan." />
      <Suspense fallback={<Skeleton className="h-96" />}>
        <Forms />
      </Suspense>
    </>
  );
}
