"use client";

import { useState, useTransition } from "react";

import { Button, ErrorText } from "@/components/ui/field";
import { manualGpuCode } from "@/lib/actions/admin-requests";

/**
 * Batch mode semi menunggu: ambil kode sementara (dibuat saat tombol ditekan, tidak ikut HTML halaman), salin,
 * tempel ke satu sel notebook Kaggle, lalu Run. Worker di PC mendeteksi hasilnya dan melanjutkan otomatis.
 */
export function ManualGpuCode({ batchId }: { batchId: string }) {
  const [code, setCode] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [pending, start] = useTransition();

  function load() {
    setError(null);
    start(async () => {
      const r = await manualGpuCode(batchId);
      if (r.ok) setCode(r.code);
      else setError(r.message);
    });
  }

  async function copy() {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Gagal menyalin otomatis. Blok teks kodenya lalu salin manual.");
    }
  }

  return (
    <div className="mt-3 space-y-2 rounded-lg border border-accent/40 bg-surface-2 p-3 text-sm">
      <p className="font-medium">Batch semi-manual menunggu dijalankan</p>
      <ol className="list-decimal space-y-0.5 pl-5 text-xs text-muted">
        <li>Buka notebook Kaggle (private). Accelerator: GPU T4 x2, Internet: ON.</li>
        <li>Tempel kode di bawah ke satu sel, lalu Run.</li>
        <li>Setelah muncul “TOTAL … dtk”, matikan sesi agar kuota GPU tidak terpakai.</li>
      </ol>
      {code ? (
        <>
          <pre className="max-h-28 overflow-auto whitespace-pre-wrap break-all rounded bg-surface p-2 font-mono text-xs">{code}</pre>
          <div className="flex gap-2">
            <Button type="button" onClick={copy}>
              {copied ? "Tersalin ✓" : "Salin kode"}
            </Button>
            <Button type="button" variant="ghost" onClick={() => setCode(null)}>
              Sembunyikan
            </Button>
          </div>
          <p className="text-xs text-muted">Kode ini berisi akses sementara ke gambar batch. Jangan dibagikan.</p>
        </>
      ) : (
        <Button type="button" onClick={load} pending={pending}>
          Tampilkan kode sementara
        </Button>
      )}
      {error ? <ErrorText>{error}</ErrorText> : null}
    </div>
  );
}
