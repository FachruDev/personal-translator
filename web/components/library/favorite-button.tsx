"use client";

import Link from "next/link";
import { useOptimistic, useTransition } from "react";

import { buttonClass } from "@/components/ui/field";
import { HeartIcon } from "@/components/ui/icons";
import { toggleFavorite } from "@/lib/actions/reading";

/** Tombol favorit. Tamu diarahkan ke halaman masuk (kembali ke komik ini setelahnya). */
export function FavoriteButton({
  seriesId,
  initial,
  signedIn,
  next,
}: {
  seriesId: string;
  initial: boolean;
  signedIn: boolean;
  next: string;
}) {
  const [pending, start] = useTransition();
  const [fav, setFav] = useOptimistic(initial);

  if (!signedIn) {
    return (
      <Link href={`/login?next=${encodeURIComponent(next)}`} className={buttonClass("secondary", "lg")}>
        <HeartIcon size={18} /> Favorit
      </Link>
    );
  }

  return (
    <button
      type="button"
      disabled={pending}
      onClick={() =>
        start(async () => {
          setFav(!fav);
          await toggleFavorite(seriesId);
        })
      }
      className={buttonClass("secondary", "lg", fav ? "!border-accent/40 !bg-accent/10 text-accent-text" : "")}
      aria-pressed={fav}
    >
      <HeartIcon size={18} className={fav ? "fill-current" : ""} />
      {fav ? "Difavoritkan" : "Favorit"}
    </button>
  );
}
