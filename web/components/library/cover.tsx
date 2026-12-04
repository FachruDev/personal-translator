import { presignImage } from "@/lib/storage";

/**
 * Sampul seri dari bucket privat (URL presigned berumur pendek). Halaman webtoon panjang dipotong rasio kartu 3:4
 * dari bagian atas. Tanpa sampul: blok judul sebagai pengganti.
 */
export async function Cover({
  storageKey,
  title,
  className = "",
  eager = false,
  alt,
}: {
  storageKey: string | null;
  title: string;
  className?: string;
  eager?: boolean;
  alt?: string;
}) {
  const src = storageKey ? await presignImage(storageKey) : null;
  return (
    <div className={`relative aspect-[3/4] overflow-hidden rounded-xl bg-surface-2 ring-1 ring-white/5 ${className}`}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element -- URL presigned berganti; optimasi gambar Next tidak dipakai
        <img
          src={src}
          alt={alt ?? `Sampul ${title}`}
          className="h-full w-full object-cover object-top"
          loading={eager ? "eager" : "lazy"}
          fetchPriority={eager ? "high" : undefined}
          decoding="async"
        />
      ) : (
        <div className="flex h-full items-center justify-center bg-gradient-to-br from-surface-3 to-surface-2 p-3 text-center text-xs font-medium text-muted">
          {title}
        </div>
      )}
    </div>
  );
}

/** Latar kabur dari sampul (hero beranda & halaman seri). Dekoratif saja. */
export async function CoverBackdrop({ storageKey }: { storageKey: string | null }) {
  const src = storageKey ? await presignImage(storageKey) : null;
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element -- dekoratif, URL presigned
        <img src={src} alt="" className="h-full w-full scale-110 object-cover object-top opacity-35 blur-3xl saturate-150" />
      ) : null}
      <div className="absolute inset-0 bg-gradient-to-b from-background/30 via-background/70 to-background" />
    </div>
  );
}
