import Link from "next/link";
import { connection } from "next/server";
import { cache, Suspense } from "react";

import { ContinueList, Empty, UpdateGrid } from "@/components/library/cards";
import { Hero } from "@/components/library/hero";
import { buttonClass } from "@/components/ui/field";
import { ChevronRightIcon, HeartIcon } from "@/components/ui/icons";
import { ListSkeleton, SectionTitle, Skeleton } from "@/components/ui/skeleton";
import { canSeePrivate, contentOwnerId, getReader } from "@/lib/dal";
import { latestUpdates, recentProgress } from "@/lib/queries/library";

async function Continue() {
  const v = await getReader();
  if (!v) return <GuestInvite />;
  const items = await recentProgress(v.userId, await contentOwnerId(), 8, await canSeePrivate());
  if (items.length === 0) return null;
  return (
    <section>
      <SectionTitle action={<Link href="/riwayat" className="text-sm text-muted hover:text-foreground">Riwayat</Link>}>
        Lanjutkan membaca
      </SectionTitle>
      <ContinueList items={items} />
    </section>
  );
}

function GuestInvite() {
  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-border bg-surface p-5 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-3.5">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent/15 text-accent-text">
          <HeartIcon size={20} />
        </span>
        <div>
          <p className="font-medium">Simpan favorit & lanjutkan dari halaman terakhir</p>
          <p className="text-sm text-muted">Membaca tetap gratis tanpa akun. Daftar hanya butuh username.</p>
        </div>
      </div>
      <Link href="/daftar" className={buttonClass("secondary", "md", "shrink-0")}>
        Buat akun gratis
      </Link>
    </section>
  );
}

// dipakai dua komponen (sorotan & daftar update) dalam satu permintaan -> satu kueri. Selalu data terbaru per
// permintaan (bukan hasil build), karena chapter terbit kapan saja dari worker.
const updates = cache(async () => {
  await connection();
  return latestUpdates(await contentOwnerId(), 19, await canSeePrivate());
});

async function Featured() {
  const [featured] = await updates();
  if (!featured) return <Empty>Belum ada komik yang terbit. Kembali lagi nanti, ya!</Empty>;
  return <Hero s={featured} />;
}

async function Updates() {
  const [featured, ...rest] = await updates();
  if (!featured) return null;
  return (
    <section>
      <SectionTitle
        action={
          <Link href="/pustaka" className="inline-flex items-center gap-0.5 text-sm text-muted hover:text-foreground">
            Semua komik <ChevronRightIcon size={16} />
          </Link>
        }
      >
        Update terbaru
      </SectionTitle>
      <UpdateGrid items={rest.length ? rest : [featured]} />
    </section>
  );
}

export default function HomePage() {
  return (
    <>
      <Suspense fallback={<Skeleton className="h-80 sm:rounded-3xl" />}>
        <Featured />
      </Suspense>
      <Suspense fallback={<Skeleton className="h-24" />}>
        <Continue />
      </Suspense>
      <Suspense fallback={<ListSkeleton rows={4} />}>
        <Updates />
      </Suspense>
    </>
  );
}
