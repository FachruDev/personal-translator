"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { LogoMark } from "@/components/brand/logo";
import { ArrowLeftIcon, ArrowUpIcon, ChevronLeftIcon, ChevronRightIcon, SparklesIcon } from "@/components/ui/icons";
import { saveProgress } from "@/lib/actions/reading";
import { AI_NOTICE } from "@/lib/site";

import { ChapterSelect } from "./chapter-select";

export type ReaderPage = { idx: number; width: number | null; height: number | null; raw: string; out: string | null };

type Props = {
  chapterId: string;
  seriesSlug: string;
  seriesTitle: string;
  number: string;
  numbers: string[];
  prev: string | null;
  next: string | null;
  initialPage: number | null;
  signedIn: boolean;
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

const iconBtn =
  "grid size-9 shrink-0 place-items-center rounded-lg text-muted transition hover:bg-white/5 hover:text-foreground";

export function Reader(props: Props) {
  const { chapterId, seriesSlug, seriesTitle, number, numbers, prev, next, initialPage, signedIn, pages } = props;
  const router = useRouter();
  const stored = useSyncExternalStore(subscribeLang, readLang, () => "id" as const);
  const [override, setOverride] = useState<"id" | "en" | null>(null);
  const lang = override ?? stored;
  const [current, setCurrent] = useState(initialPage ?? 1);
  const [showBars, setShowBars] = useState(true);
  const refs = useRef<Map<number, HTMLImageElement>>(new Map());
  const saved = useRef(initialPage ?? 0);
  const refreshed = useRef(false);
  const lastY = useRef(0);

  // lanjutkan dari posisi terakhir
  useEffect(() => {
    if (initialPage && initialPage > 1) refs.current.get(initialPage)?.scrollIntoView({ block: "start" });
  }, [initialPage]);

  // halaman yang sedang dilihat = gambar paling atas yang terlihat di tengah layar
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

  // bilah atas/bawah otomatis sembunyi saat menggulir ke bawah, muncul lagi saat ke atas
  useEffect(() => {
    const onScroll = () => {
      const y = window.scrollY;
      const nearEnd = window.innerHeight + y > document.body.scrollHeight - 400;
      if (Math.abs(y - lastY.current) > 12) setShowBars(y < lastY.current || y < 80 || nearEnd);
      lastY.current = y;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // simpan progres (hanya akun; debounce 2 dtk) dan saat tab disembunyikan
  const flush = useCallback(() => {
    if (!signedIn || current === saved.current) return;
    saved.current = current;
    saveProgress(chapterId, current).catch(() => {});
  }, [chapterId, current, signedIn]);

  useEffect(() => {
    const t = setTimeout(flush, 2000);
    const onHide = () => document.visibilityState === "hidden" && flush();
    document.addEventListener("visibilitychange", onHide);
    return () => {
      clearTimeout(t);
      document.removeEventListener("visibilitychange", onHide);
    };
  }, [flush]);

  function setLang(n: "id" | "en") {
    setOverride(n);
    try {
      localStorage.setItem(LANG_KEY, n);
    } catch {}
  }

  // URL gambar presigned berumur terbatas: bila kedaluwarsa, minta URL baru sekali
  function onImgError() {
    if (!refreshed.current) {
      refreshed.current = true;
      router.refresh();
    }
  }

  const total = pages.length;
  const pct = total ? Math.round((current / total) * 100) : 0;
  const chapterHref = (n: string) => `/baca/${seriesSlug}/${n}`;

  return (
    <div className="min-h-screen bg-black">
      {/* bilah atas */}
      <header
        className={`fixed inset-x-0 top-0 z-30 border-b border-white/5 bg-background/85 backdrop-blur-xl transition-transform duration-300 ${
          showBars ? "translate-y-0" : "-translate-y-full"
        }`}
      >
        <div className="mx-auto flex h-14 max-w-3xl items-center gap-2 px-2 sm:px-3">
          <Link href={`/seri/${seriesSlug}`} className={iconBtn} aria-label={`Kembali ke ${seriesTitle}`}>
            <ArrowLeftIcon size={20} />
          </Link>
          <div className="min-w-0 flex-1">
            <Link href={`/seri/${seriesSlug}`} className="block truncate text-sm font-semibold hover:text-accent-text">
              {seriesTitle}
            </Link>
            <ChapterSelect current={number} numbers={numbers} hrefFor={chapterHref} />
          </div>
          <div role="group" aria-label="Bahasa gambar" className="flex shrink-0 rounded-lg border border-white/10 p-0.5 text-xs font-semibold">
            {(["id", "en"] as const).map((l) => (
              <button
                key={l}
                type="button"
                onClick={() => setLang(l)}
                aria-pressed={lang === l}
                aria-label={l === "id" ? "Gambar bahasa Indonesia" : "Gambar asli (Inggris)"}
                className={`rounded-md px-2 py-1 transition ${lang === l ? "bg-white/10 text-foreground" : "text-subtle hover:text-foreground"}`}
              >
                {l.toUpperCase()}
              </button>
            ))}
          </div>
        </div>
        <div className="h-0.5 bg-white/5" aria-hidden>
          <div className="h-full bg-accent transition-[width] duration-300" style={{ width: `${pct}%` }} />
        </div>
      </header>

      <main className="mx-auto max-w-3xl pt-14">
        <p className="flex items-start gap-2 px-4 py-3 text-xs leading-relaxed text-subtle">
          <SparklesIcon size={14} className="mt-0.5 shrink-0 text-accent-text" />
          {AI_NOTICE}
        </p>
        <div onClick={() => setShowBars((s) => !s)}>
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
              fetchPriority={i === 0 ? "high" : undefined}
              decoding="async"
              onError={onImgError}
              className="block h-auto w-full select-none"
              draggable={false}
            />
          ))}
        </div>

        {/* akhir chapter */}
        <section className="space-y-4 px-4 pt-10 pb-28 text-center">
          <LogoMark className="mx-auto size-8 opacity-80" />
          <p className="text-sm text-muted">
            Akhir dari <span className="font-medium text-foreground">Chapter {number}</span>
          </p>
          {next ? (
            <Link
              href={chapterHref(next)}
              className="mx-auto flex h-12 max-w-sm items-center justify-center gap-2 rounded-xl bg-accent text-sm font-semibold text-accent-foreground transition hover:bg-accent-hover"
            >
              Lanjut Chapter {next} <ChevronRightIcon size={18} />
            </Link>
          ) : (
            <p className="mx-auto max-w-sm rounded-xl border border-white/10 px-4 py-3 text-sm text-muted">
              Ini chapter terbaru. Chapter berikutnya akan muncul di beranda saat sudah terbit.
            </p>
          )}
          <div className="flex justify-center gap-2 text-sm">
            {prev ? (
              <Link href={chapterHref(prev)} className="rounded-lg px-3 py-2 text-muted hover:bg-white/5 hover:text-foreground">
                ← Chapter {prev}
              </Link>
            ) : null}
            <Link href={`/seri/${seriesSlug}`} className="rounded-lg px-3 py-2 text-muted hover:bg-white/5 hover:text-foreground">
              Semua chapter
            </Link>
          </div>
          {!signedIn ? (
            <p className="text-xs text-subtle">
              <Link href={`/daftar?next=${encodeURIComponent(chapterHref(number))}`} className="text-accent-text hover:underline">
                Buat akun gratis
              </Link>{" "}
              agar posisi baca & favorit tersimpan.
            </p>
          ) : null}
        </section>
      </main>

      {/* bilah bawah */}
      <nav
        aria-label="Navigasi chapter"
        className={`fixed inset-x-0 bottom-0 z-30 pb-[env(safe-area-inset-bottom)] transition-transform duration-300 ${
          showBars ? "translate-y-0" : "translate-y-[150%]"
        }`}
      >
        <div className="mx-auto mb-3 flex w-fit items-center gap-1 rounded-2xl border border-white/10 bg-background/85 p-1.5 shadow-2xl shadow-black/60 backdrop-blur-xl">
          {prev ? (
            <Link href={chapterHref(prev)} className={iconBtn} aria-label={`Chapter sebelumnya (${prev})`}>
              <ChevronLeftIcon size={20} />
            </Link>
          ) : (
            <span className={`${iconBtn} opacity-30`} aria-hidden>
              <ChevronLeftIcon size={20} />
            </span>
          )}
          <span className="min-w-24 px-2 text-center text-xs text-muted tabular-nums">
            {current} / {total}
          </span>
          <button
            type="button"
            className={iconBtn}
            aria-label="Kembali ke atas"
            onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
          >
            <ArrowUpIcon size={18} />
          </button>
          {next ? (
            <Link href={chapterHref(next)} className={iconBtn} aria-label={`Chapter berikutnya (${next})`}>
              <ChevronRightIcon size={20} />
            </Link>
          ) : (
            <span className={`${iconBtn} opacity-30`} aria-hidden>
              <ChevronRightIcon size={20} />
            </span>
          )}
        </div>
      </nav>
    </div>
  );
}
