"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { saveProgress } from "@/lib/actions/reading";

export type ReaderPage = { idx: number; width: number | null; height: number | null; raw: string; out: string | null };

type Props = {
  chapterId: string;
  seriesSlug: string;
  seriesTitle: string;
  number: string;
  prev: string | null;
  next: string | null;
  initialPage: number | null;
  pages: ReaderPage[];
};

const LANG_KEY = "pt-reader-lang";

function readLang(): "id" | "en" {
  try {
    return localStorage.getItem(LANG_KEY) === "en" ? "en" : "id";
  } catch {
    return "id";
  }
}

function subscribeLang(cb: () => void) {
  window.addEventListener("storage", cb);
  return () => window.removeEventListener("storage", cb);
}

export function Reader({ chapterId, seriesSlug, seriesTitle, number, prev, next, initialPage, pages }: Props) {
  const router = useRouter();
  const stored = useSyncExternalStore(subscribeLang, readLang, () => "id" as const);
  const [override, setOverride] = useState<"id" | "en" | null>(null);
  const lang = override ?? stored;
  const [current, setCurrent] = useState(initialPage ?? 1);
  const [showBars, setShowBars] = useState(true);
  const refs = useRef<Map<number, HTMLImageElement>>(new Map());
  const saved = useRef(initialPage ?? 0);
  const refreshed = useRef(false);

  // lanjutkan dari posisi terakhir
  useEffect(() => {
    if (initialPage && initialPage > 1) refs.current.get(initialPage)?.scrollIntoView({ block: "start" });
  }, [initialPage]);

  // halaman yang sedang dilihat = gambar paling atas yang terlihat
  useEffect(() => {
    const visible = new Set<number>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          const idx = Number((e.target as HTMLElement).dataset.idx);
          if (e.isIntersecting) visible.add(idx);
          else visible.delete(idx);
        }
        if (visible.size) setCurrent(Math.min(...visible));
      },
      { rootMargin: "-40% 0px -40% 0px" },
    );
    refs.current.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [pages]);

  // simpan progres (debounce 2 dtk) dan saat tab disembunyikan
  const flush = useCallback(() => {
    if (current !== saved.current) {
      saved.current = current;
      saveProgress(chapterId, current).catch(() => {});
    }
  }, [chapterId, current]);

  useEffect(() => {
    const t = setTimeout(flush, 2000);
    const onHide = () => document.visibilityState === "hidden" && flush();
    document.addEventListener("visibilitychange", onHide);
    return () => {
      clearTimeout(t);
      document.removeEventListener("visibilitychange", onHide);
    };
  }, [flush]);

  function toggleLang() {
    const n = lang === "id" ? "en" : "id";
    setOverride(n);
    try {
      localStorage.setItem(LANG_KEY, n);
    } catch {}
  }

  // URL gambar presigned berlaku ±1 jam: bila kedaluwarsa, minta URL baru sekali
  function onImgError() {
    if (!refreshed.current) {
      refreshed.current = true;
      router.refresh();
    }
  }

  const bar = `fixed inset-x-0 z-20 bg-background/90 backdrop-blur transition-transform ${showBars ? "" : "pointer-events-none"}`;

  return (
    <div className="min-h-screen bg-black">
      <header className={`${bar} top-0 border-b border-border ${showBars ? "translate-y-0" : "-translate-y-full"}`}>
        <div className="mx-auto flex max-w-3xl items-center gap-3 px-3 py-2.5">
          <Link href={`/seri/${seriesSlug}`} className="shrink-0 rounded-md px-2 py-1 text-lg text-muted hover:text-foreground" aria-label="Kembali ke seri">
            ←
          </Link>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{seriesTitle}</p>
            <p className="text-xs text-muted">
              Chapter {number} · hal. {current}/{pages.length}
            </p>
          </div>
          <button
            type="button"
            onClick={toggleLang}
            className="shrink-0 rounded-md border border-border px-2.5 py-1 text-xs font-bold"
            aria-label="Ganti bahasa gambar"
          >
            <span className={lang === "id" ? "text-accent" : "text-muted"}>ID</span>
            <span className="text-muted"> / </span>
            <span className={lang === "en" ? "text-accent" : "text-muted"}>EN</span>
          </button>
        </div>
      </header>

      <div className="mx-auto max-w-3xl" onClick={() => setShowBars((s) => !s)}>
        {pages.map((p, i) => (
          // eslint-disable-next-line @next/next/no-img-element -- URL presigned; dimensi dari DB mencegah loncat
          <img
            key={p.idx}
            ref={(el) => {
              if (el) refs.current.set(p.idx, el);
              else refs.current.delete(p.idx);
            }}
            data-idx={p.idx}
            src={lang === "en" || !p.out ? p.raw : p.out}
            width={p.width ?? undefined}
            height={p.height ?? undefined}
            alt={`Halaman ${p.idx}`}
            loading={i < 2 ? "eager" : "lazy"}
            decoding="async"
            onError={onImgError}
            className="block h-auto w-full select-none"
            draggable={false}
          />
        ))}
      </div>

      <nav className="mx-auto flex max-w-3xl gap-3 px-3 py-6">
        {prev ? (
          <Link href={`/baca/${seriesSlug}/${prev}`} className="flex-1 rounded-lg border border-border py-3 text-center text-sm">
            ← Ch. {prev}
          </Link>
        ) : (
          <span className="flex-1" />
        )}
        {next ? (
          <Link
            href={`/baca/${seriesSlug}/${next}`}
            className="flex-1 rounded-lg bg-accent py-3 text-center text-sm font-semibold text-accent-foreground"
          >
            Ch. {next} →
          </Link>
        ) : (
          <Link href={`/seri/${seriesSlug}`} className="flex-1 rounded-lg border border-border py-3 text-center text-sm">
            Chapter terbaru — kembali ke seri
          </Link>
        )}
      </nav>
    </div>
  );
}
