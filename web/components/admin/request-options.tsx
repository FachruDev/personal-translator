/** Pilihan per chapter yang ikut dikirim ke worker (disimpan di chapters.meta.options). */

const selectClass = "rounded-lg border border-border bg-surface-2 px-3 py-2.5";

export function ReasoningSelect({ name = "reasoning" }: { name?: string }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="text-muted">Mode berpikir GLM</span>
      <select name={name} defaultValue="default" className={selectClass}>
        <option value="default">Default (kualitas 9/10)</option>
        <option value="medium">Medium</option>
        <option value="low">Low (±3× lebih cepat, ⅓ biaya)</option>
      </select>
    </label>
  );
}

export function ReviewCheckbox({ name = "review" }: { name?: string }) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" name={name} value="on" className="mt-0.5 size-4 accent-accent" />
      <span>
        Periksa gambar dulu sebelum scan GPU
        <span className="block text-xs text-muted">
          Chapter berhenti setelah gambar terambil. Buka “Periksa gambar” di halaman Status untuk menghapus halaman yang
          salah, lalu lanjutkan.
        </span>
      </span>
    </label>
  );
}

export function GpuModeSelect({ name = "gpu" }: { name?: string }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="text-muted">Mode GPU (scan & hapus teks di Kaggle)</span>
      <select name={name} defaultValue="default" className={selectClass}>
        <option value="default">Default (ikut pengaturan engine)</option>
        <option value="semi">Semi-manual: saya jalankan kode sementara di notebook (cepat, tanpa antre)</option>
        <option value="auto">Otomatis: dikirim lewat Kaggle API (bisa antre lama)</option>
      </select>
    </label>
  );
}
