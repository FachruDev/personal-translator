import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Empty, SeriesGrid } from "@/components/library/cards";
import { SignInPrompt } from "@/components/library/sign-in-prompt";
import { buttonClass } from "@/components/ui/field";
import { HeartIcon } from "@/components/ui/icons";
import { SectionSkeleton, SectionTitle } from "@/components/ui/skeleton";
import { canSeePrivate, contentOwnerId, getReader } from "@/lib/dal";
import { favoriteSeries } from "@/lib/queries/library";

export const metadata: Metadata = { title: "Favorit", robots: { index: false, follow: false } };

async function List() {
  const v = await getReader();
  if (!v) {
    return (
      <SignInPrompt
        icon={<HeartIcon size={22} />}
        title="Simpan komik favoritmu"
        text="Masuk atau buat akun gratis untuk menandai komik dan menemukannya lagi dengan cepat."
        next="/favorit"
      />
    );
  }
  const items = await favoriteSeries(v.userId, await contentOwnerId(), await canSeePrivate());
  return items.length ? (
    <SeriesGrid items={items} />
  ) : (
    <Empty action={<Link href="/pustaka" className={buttonClass("secondary")}>Jelajahi pustaka</Link>}>
      Belum ada favorit. Tekan tombol hati di halaman komik untuk menyimpannya di sini.
    </Empty>
  );
}

export default function FavoritesPage() {
  return (
    <section>
      <SectionTitle as="h1">Favorit</SectionTitle>
      <Suspense fallback={<SectionSkeleton />}>
        <List />
      </Suspense>
    </section>
  );
}
