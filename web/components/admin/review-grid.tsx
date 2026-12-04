"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { Button, ErrorText } from "@/components/ui/field";
import { submitReview } from "@/lib/actions/admin-review";
import type { ReviewPage } from "@/lib/queries/review";

/**
 * Grid halaman hasil collect: klik gambar untuk menandai halaman yang salah (iklan, chapter lain, rusak), lalu hapus
 * dan/atau lanjutkan ke scan GPU. Gambar dimuat malas (lazy) karena satu chapter bisa puluhan halaman besar.
 */
export function ReviewGrid({ chapterId, pages, editable }: { chapterId: string; pages: ReviewPage[]; editable: boolean }) {
  const router = useRouter();
  const [marked, setMarked] = useState<Set<number>>(new Set());
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [pending, start] = useTransition();

  function toggle(idx: number) {
    if (!editable) return;
    setMarked((m) => {
      const n = new Set(m);
      if (n.has(idx)) n.delete(idx);
      else n.add(idx);
      return n;
    });
  }

  function send(proceed: boolean) {
    setMsg(null);
    start(async () => {
      const r = await submitReview({ chapterId, delete: [...marked], proceed });
      setMsg(r ? { ok: r.ok, text: r.message } : null);
      if (r?.ok) {
        setMarked(new Set());
        if (proceed) router.push("/admin");
      }
    });
  }

  const left = pages.length - marked.size;
  return (
    <div className="space-y-4">
      {editable ? (
        <div className="sticky top-14 z-10 space-y-2 rounded-2xl border border-border bg-surface/95 p-3.5 backdrop-blur lg:top-2">
          <p className="text-sm">
            {marked.size ? (
              <>
                <span className="font-semibold text-danger">{marked.size} ditandai</span> · {left} halaman tersisa
                <span className="text-muted"> ({[...marked].sort((a, b) => a - b).join(", ")})</span>
              </>
            ) : (
              <span className="text-muted">Klik gambar untuk menandai halaman yang salah.</span>
            )}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={() => send(true)} pending={pending} disabled={left < 1}>
              {marked.size ? `Hapus ${marked.size} & lanjutkan` : "Semua benar, lanjutkan"}
            </Button>
            {marked.size ? (
              <>
                <Button type="button" variant="danger" onClick={() => send(false)} pending={pending} disabled={left < 1}>
                  Hapus saja (periksa lagi)
                </Button>
                <Button type="button" variant="ghost" onClick={() => setMarked(new Set())} disabled={pending}>
                  Batal tandai
                </Button>
              </>
            ) : null}
          </div>
          {msg ? (msg.ok ? <p className="text-sm text-success">{msg.text}</p> : <ErrorText>{msg.text}</ErrorText>) : null}
        </div>
      ) : null}
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {pages.map((p) => {
          const on = marked.has(p.idx);
          return (
            <li key={p.idx}>
              <button
                type="button"
                onClick={() => toggle(p.idx)}
                aria-pressed={on}
                aria-label={`Halaman ${p.idx}${on ? " (ditandai untuk dihapus)" : ""}`}
                disabled={!editable}
                className={`relative block w-full overflow-hidden rounded-lg border-2 text-left transition ${
                  on ? "border-danger opacity-60" : "border-border hover:border-border-strong"
                }`}
              >
                {/* eslint-disable-next-line @next/next/no-img-element -- URL presigned berumur pendek, bukan aset statis */}
                <img src={p.url} alt={`Halaman ${p.idx}`} loading="lazy" className="h-80 w-full bg-black/80 object-contain" />
                <span className="absolute left-1 top-1 rounded bg-black/70 px-1.5 py-0.5 text-xs font-semibold text-white">
                  {p.idx}
                </span>
                {on ? (
                  <span className="absolute inset-0 grid place-items-center bg-danger/30 text-sm font-bold text-white">
                    Hapus
                  </span>
                ) : null}
                <span className="block bg-surface px-2 py-1 text-[11px] text-muted">
                  {p.width && p.height ? `${p.width}×${p.height}` : "?"}
                  {p.bytes ? ` · ${Math.round(p.bytes / 1024)} KB` : ""}
                </span>
              </button>
              <a href={p.url} target="_blank" rel="noreferrer" className="mt-1 block text-center text-xs text-accent-text hover:underline">
                Lihat ukuran penuh ↗
              </a>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
