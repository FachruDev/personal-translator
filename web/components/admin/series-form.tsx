"use client";

import { useActionState, useState, useTransition } from "react";

import { Button, Checkbox, Field, inputClass } from "@/components/ui/field";
import { coverUploadUrl, saveSeries, setCover } from "@/lib/actions/admin-content";

type Props = {
  id: string;
  title: string;
  synopsis: string;
  glossary: string;
  hasCustomCover: boolean;
  isPrivate: boolean;
};

export function SeriesForm({ id, title, synopsis, glossary, hasCustomCover, isPrivate }: Props) {
  const [state, action, pending] = useActionState(saveSeries, null);
  return (
    <form action={action} className="space-y-3">
      <input type="hidden" name="id" value={id} />
      <Field label="Judul tampilan" name="title" defaultValue={title} required />
      <Checkbox
        name="isPrivate"
        value="on"
        defaultChecked={isPrivate}
        label="Privat — hanya saya yang bisa melihat"
        hint="Tidak tampil untuk tamu & pembaca: beranda, pustaka, pencarian, sitemap, dan tautan langsung (404)."
      />
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium text-muted">Sinopsis (kosong = pakai catatan glosarium)</span>
        <textarea name="synopsis" rows={4} defaultValue={synopsis} className={inputClass} />
      </label>
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium text-muted">Glosarium (JSON: names, style, terms, notes, translate) — dipakai GLM</span>
        <textarea
          name="glossary"
          rows={10}
          defaultValue={glossary}
          spellCheck={false}
          className={`${inputClass} font-mono !text-xs`}
        />
      </label>
      {state ? <p className={`text-sm ${state.ok ? "text-success" : "text-danger"}`}>{state.message}</p> : null}
      <Button type="submit" pending={pending}>
        Simpan
      </Button>
      <CoverUpload seriesId={id} hasCustomCover={hasCustomCover} />
    </form>
  );
}

function CoverUpload({ seriesId, hasCustomCover }: { seriesId: string; hasCustomCover: boolean }) {
  const [pending, start] = useTransition();
  const [msg, setMsg] = useState<string | null>(null);
  function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    start(async () => {
      try {
        const { key, url } = await coverUploadUrl(seriesId, file.type, file.size);
        const put = await fetch(url, { method: "PUT", body: file, headers: { "Content-Type": file.type } });
        if (!put.ok) throw new Error(`Unggah gagal (HTTP ${put.status}).`);
        setMsg((await setCover(seriesId, key))?.message ?? null);
      } catch (err) {
        setMsg(err instanceof Error ? err.message : "Gagal.");
      }
    });
  }
  return (
    <div className="space-y-2 border-t border-border pt-4 text-sm">
      <p className="text-muted">Sampul (default otomatis dari halaman pertama)</p>
      <input type="file" accept="image/webp,image/jpeg,image/png" onChange={onFile} disabled={pending} />
      {hasCustomCover ? (
        <button type="button" className="ml-3 text-xs text-accent-text hover:underline" onClick={() => start(async () => setMsg((await setCover(seriesId, null))?.message ?? null))}>
          Kembalikan ke otomatis
        </button>
      ) : null}
      {msg ? <p className="text-xs text-muted">{pending ? "Memproses…" : msg}</p> : null}
    </div>
  );
}
