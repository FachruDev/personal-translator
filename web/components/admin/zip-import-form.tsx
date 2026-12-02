"use client";

import { useState } from "react";

import { Button, ErrorText, Field } from "@/components/ui/field";
import { importZip, zipUploadUrl } from "@/lib/actions/admin-requests";

import { ReasoningSelect } from "./add-links-form";

/** Impor satu chapter dari .zip: unggah langsung ke storage (URL presigned), lalu minta worker mengimpor. */
export function ZipImportForm({ seriesOptions }: { seriesOptions: string[] }) {
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [progress, setProgress] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const file = fd.get("file");
    if (!(file instanceof File) || !file.name.toLowerCase().endsWith(".zip")) {
      return setMsg({ ok: false, text: "Pilih berkas .zip." });
    }
    setMsg(null);
    try {
      setProgress("Menyiapkan unggahan…");
      const { key, url } = await zipUploadUrl(file.name, file.size);
      setProgress(`Mengunggah ${(file.size / 1e6).toFixed(1)} MB…`);
      const put = await fetch(url, { method: "PUT", body: file, headers: { "Content-Type": "application/zip" } });
      if (!put.ok) throw new Error(`Unggah gagal (HTTP ${put.status}).`);
      setProgress("Mengirim ke worker…");
      const r = await importZip({
        key,
        series: String(fd.get("series") ?? ""),
        chapter: String(fd.get("chapter") ?? ""),
        title: String(fd.get("title") ?? "") || undefined,
        site: String(fd.get("site") ?? "") || undefined,
        reasoning: (String(fd.get("reasoning") ?? "default") as "default") || undefined,
      });
      setMsg(r ? { ok: r.ok, text: r.message } : null);
      if (r?.ok) form.reset();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Gagal mengunggah." });
    } finally {
      setProgress(null);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="text-muted">Berkas .zip berisi gambar halaman (satu chapter)</span>
        <input name="file" type="file" accept=".zip,application/zip" required className="text-sm" />
      </label>
      <Field label="Seri (pilih yang ada atau ketik baru)" name="series" list="series-options" required />
      <datalist id="series-options">
        {seriesOptions.map((s) => (
          <option key={s} value={s} />
        ))}
      </datalist>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Nomor chapter" name="chapter" inputMode="decimal" placeholder="16" required />
        <Field label="Situs asal (opsional)" name="site" placeholder="toonz.to" />
      </div>
      <Field label="Judul seri (opsional, untuk seri baru)" name="title" />
      <ReasoningSelect />
      {progress ? <p className="text-sm text-muted">{progress}</p> : null}
      {msg ? (msg.ok ? <p className="text-sm text-success">{msg.text}</p> : <ErrorText>{msg.text}</ErrorText>) : null}
      <Button type="submit" pending={progress !== null}>
        Unggah & impor
      </Button>
    </form>
  );
}
