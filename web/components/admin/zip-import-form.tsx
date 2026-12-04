"use client";

import { useState } from "react";

import { Button, ErrorText, Field } from "@/components/ui/field";
import { importZip, zipUploadUrl } from "@/lib/actions/admin-requests";
import { CHAPTER_RE, guessChapter } from "@/lib/zip-names";

import { GpuModeSelect, ReasoningSelect, ReviewCheckbox } from "./request-options";

const MAX_FILES = 30;

type RowState = "siap" | "mengunggah" | "terkirim" | "gagal";
type Row = { id: string; file: File; chapter: string; state: RowState; note?: string };

const stateClass: Record<RowState, string> = {
  siap: "text-muted",
  mengunggah: "text-warning",
  terkirim: "text-success",
  gagal: "text-danger",
};

/**
 * Impor banyak chapter dari .zip (satu zip = satu chapter). Setiap berkas diunggah langsung ke storage (URL
 * presigned), lalu worker diminta mengimpornya. Berkas diproses berurutan agar unggahan besar tidak berebut koneksi.
 */
export function ZipImportForm({ seriesOptions }: { seriesOptions: string[] }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const patch = (id: string, p: Partial<Row>) => setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...p } : r)));

  function onFiles(e: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.currentTarget.files ?? []).filter((f) => f.name.toLowerCase().endsWith(".zip"));
    setMsg(files.length > MAX_FILES ? { ok: false, text: `Maks ${MAX_FILES} zip sekali kirim.` } : null);
    const byChapter = (r: Row) => (r.chapter ? Number(r.chapter) : Number.POSITIVE_INFINITY);
    setRows(
      files
        .slice(0, MAX_FILES)
        .map((file): Row => ({ id: crypto.randomUUID(), file, chapter: guessChapter(file.name), state: "siap" }))
        .sort((a, b) => byChapter(a) - byChapter(b) || a.file.name.localeCompare(b.file.name, undefined, { numeric: true })),
    );
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const todo = rows.filter((r) => r.state !== "terkirim");
    if (!todo.length) return setMsg({ ok: false, text: "Pilih minimal satu berkas .zip." });
    const bad = todo.find((r) => !CHAPTER_RE.test(r.chapter.trim()));
    if (bad) return setMsg({ ok: false, text: `Nomor chapter untuk ${bad.file.name} belum benar (mis. 16 atau 15.5).` });
    const nums = rows.map((r) => r.chapter.trim());
    const dup = nums.find((n, i) => nums.indexOf(n) !== i);
    if (dup) return setMsg({ ok: false, text: `Chapter ${dup} dipakai lebih dari satu zip.` });

    const shared = {
      series: String(fd.get("series") ?? ""),
      title: String(fd.get("title") ?? "") || undefined,
      site: String(fd.get("site") ?? "") || undefined,
      reasoning: String(fd.get("reasoning") ?? "default") as "default",
      gpu: String(fd.get("gpu") ?? "default") as "default",
      review: fd.get("review") === "on",
    };
    setMsg(null);
    setBusy(true);
    let sent = 0;
    for (const r of todo) {
      try {
        patch(r.id, { state: "mengunggah", note: `${(r.file.size / 1e6).toFixed(1)} MB` });
        const { key, url } = await zipUploadUrl(r.file.name, r.file.size);
        const put = await fetch(url, { method: "PUT", body: r.file, headers: { "Content-Type": "application/zip" } });
        if (!put.ok) throw new Error(`unggah gagal (HTTP ${put.status})`);
        const res = await importZip({ key, chapter: r.chapter.trim(), ...shared });
        if (!res?.ok) throw new Error(res?.message ?? "ditolak");
        patch(r.id, { state: "terkirim", note: undefined });
        sent++;
      } catch (err) {
        patch(r.id, { state: "gagal", note: err instanceof Error ? err.message : "gagal" });
      }
    }
    setBusy(false);
    setMsg({
      ok: sent === todo.length,
      text: `${sent}/${todo.length} zip dikirim ke worker.${sent < todo.length ? " Kirim ulang untuk mencoba yang gagal." : ""}`,
    });
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3">
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="text-muted">Berkas .zip berisi gambar halaman (satu zip = satu chapter, boleh banyak)</span>
        <input type="file" accept=".zip,application/zip" multiple onChange={onFiles} disabled={busy} className="text-sm" />
      </label>
      {rows.length ? (
        <ul className="divide-y divide-border rounded-lg border border-border text-sm">
          {rows.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-2 p-2">
              <span className="min-w-0 flex-1 truncate font-mono text-xs" title={r.file.name}>
                {r.file.name}
              </span>
              <label className="flex items-center gap-1 text-xs text-muted">
                Ch.
                <input
                  value={r.chapter}
                  onChange={(e) => patch(r.id, { chapter: e.currentTarget.value })}
                  inputMode="decimal"
                  disabled={busy || r.state === "terkirim"}
                  aria-label={`Nomor chapter untuk ${r.file.name}`}
                  className="w-16 rounded border border-border bg-surface-2 px-2 py-1 text-sm text-foreground"
                />
              </label>
              <span className={`w-28 text-right text-xs ${stateClass[r.state]}`} title={r.note}>
                {r.state}
                {r.note ? ` · ${r.note}` : ""}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <Field label="Seri (pilih yang ada atau ketik baru)" name="series" list="series-options" required />
      <datalist id="series-options">
        {seriesOptions.map((s) => (
          <option key={s} value={s} />
        ))}
      </datalist>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Situs asal (opsional)" name="site" placeholder="toonz.to" />
        <Field label="Judul seri (opsional, seri baru)" name="title" />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <ReasoningSelect />
        <GpuModeSelect />
      </div>
      <ReviewCheckbox />
      {msg ? (msg.ok ? <p className="text-sm text-success">{msg.text}</p> : <ErrorText>{msg.text}</ErrorText>) : null}
      <Button type="submit" pending={busy}>
        Unggah & impor {rows.length > 1 ? `${rows.filter((r) => r.state !== "terkirim").length} zip` : ""}
      </Button>
    </form>
  );
}
