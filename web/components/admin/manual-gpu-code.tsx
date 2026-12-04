"use client";

import { useState, useTransition } from "react";

import { Button, ErrorText } from "@/components/ui/field";
import { guardGpuCode } from "@/lib/actions/admin-gpu";
import { manualGpuCode } from "@/lib/actions/admin-requests";

type Result = { ok: true; code: string } | { ok: false; message: string };

/** Kotak kode sementara: dibuat saat tombol ditekan (tidak ikut HTML halaman), bisa disalin, lalu disembunyikan. */
function CodeCard({
  title,
  steps,
  button,
  warning,
  load,
  tone = "accent",
}: {
  title: string;
  steps: string[];
  button: string;
  warning: string;
  load: () => Promise<Result>;
  tone?: "accent" | "plain";
}) {
  const [code, setCode] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [pending, start] = useTransition();

  function fetchCode() {
    setError(null);
    start(async () => {
      const r = await load();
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
    <div
      className={`mt-3 space-y-2 rounded-xl border bg-surface-2 p-3.5 text-sm ${tone === "accent" ? "border-warning/40" : "border-border"}`}
    >
      <p className="font-medium">{title}</p>
      <ol className="list-decimal space-y-0.5 pl-5 text-xs text-muted">
        {steps.map((s) => (
          <li key={s}>{s}</li>
        ))}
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
          <p className="text-xs text-muted">{warning}</p>
        </>
      ) : (
        <Button type="button" onClick={fetchCode} pending={pending}>
          {button}
        </Button>
      )}
      {error ? <ErrorText>{error}</ErrorText> : null}
    </div>
  );
}

/** Batch mode semi yang menunggu: kode sekali jalan untuk batch ini saja. */
export function ManualGpuCode({ batchId }: { batchId: string }) {
  return (
    <CodeCard
      title="Batch semi-manual menunggu dijalankan"
      steps={[
        "Bila notebook penjaga sedang berjalan, batch ini diambil otomatis; tidak perlu apa-apa.",
        "Tanpa penjaga: buka notebook Kaggle (private, GPU T4 x2, Internet ON) atau Colab (T4).",
        "Tempel kode di bawah ke satu sel lalu Run; setelah “TOTAL … dtk”, matikan sesi.",
      ]}
      button="Tampilkan kode batch ini"
      warning="Kode ini berisi akses sementara ke gambar batch. Jangan dibagikan."
      load={() => manualGpuCode(batchId)}
    />
  );
}

/** Notebook penjaga: satu kode per sesi (12 jam) yang mengambil setiap batch semi baru secara otomatis. */
export function GuardGpuCode() {
  return (
    <CodeCard
      tone="plain"
      title="Notebook penjaga GPU (mode semi)"
      steps={[
        "Buka notebook Kaggle (private, GPU T4 x2, Internet ON) atau Colab (Runtime → T4 GPU).",
        "Tempel kode penjaga ke satu sel lalu Run, dan biarkan tab tetap terbuka.",
        "Setiap batch semi baru diproses otomatis. Hentikan sel bila selesai; kode berlaku 12 jam.",
      ]}
      button="Tampilkan kode penjaga"
      warning="Selama 12 jam kode ini bisa mengakses gambar setiap batch semi. Jangan dibagikan; notebook harus private."
      load={guardGpuCode}
    />
  );
}
