"use client";

import { useState, useTransition } from "react";

import { retryChapter } from "@/lib/actions/admin-requests";

const OPTIONS = [
  { value: "collect", label: "Ambil ulang dari situs" },
  { value: "detect", label: "Deteksi ulang (GPU)" },
  { value: "translate", label: "Terjemah ulang (pakai cache)" },
  { value: "translate-fresh", label: "Terjemah ulang dari awal" },
  { value: "publish", label: "Render ulang saja" },
] as const;

export function RetryMenu({ chapterId }: { chapterId: string }) {
  const [pending, start] = useTransition();
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <div className="flex items-center gap-2">
      <select
        aria-label="Ulangi dari tahap"
        defaultValue=""
        disabled={pending}
        onChange={(e) => {
          const v = e.target.value;
          e.target.value = "";
          if (!v) return;
          const fresh = v === "translate-fresh";
          if (fresh && !confirm("Terjemahan lama chapter ini dihapus dan GLM dipanggil lagi (berbayar). Lanjut?")) return;
          start(async () => {
            const r = await retryChapter({ chapterId, stage: fresh ? "translate" : (v as "collect"), fresh });
            setMsg(r?.message ?? null);
          });
        }}
        className="h-8 rounded-lg border border-border bg-surface-2 px-2 text-xs text-muted hover:border-border-strong"
      >
        <option value="">Ulangi…</option>
        {OPTIONS.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      {msg ? <span className="text-xs text-muted">{msg}</span> : null}
    </div>
  );
}
