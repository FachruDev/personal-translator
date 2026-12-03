/**
 * Filter daftar chapter di halaman Status, dikelompokkan per tahap pipeline. Disimpan di URL (`/admin?f=terjemah`)
 * agar tetap terpilih saat halaman menyegarkan diri otomatis dan bisa di-bookmark.
 */
export const FILTERS = [
  { key: "aktif", label: "Aktif & 2 hari", statuses: null },
  {
    key: "perlu",
    label: "Perlu tindakan",
    statuses: ["needs_review", "needs_verification", "failed", "blocked", "paused"],
  },
  { key: "ambil", label: "Mengambil", statuses: ["queued", "collecting"] },
  { key: "gpu", label: "GPU", statuses: ["collected", "detecting"] },
  { key: "terjemah", label: "Menerjemah", statuses: ["detected", "translating", "translated"] },
  { key: "render", label: "Merender", statuses: ["publishing"] },
  { key: "terbit", label: "Terbit", statuses: ["published"] },
  { key: "semua", label: "Semua", statuses: null },
] as const satisfies readonly { key: string; label: string; statuses: readonly string[] | null }[];

export type FilterKey = (typeof FILTERS)[number]["key"];
export type StatusFilter = (typeof FILTERS)[number];

const DEFAULT: FilterKey = "aktif";

/** Nilai `?f=` dari URL -> filter yang dikenal (selain itu: bawaan "aktif"). */
export function parseFilter(v: string | string[] | undefined): StatusFilter {
  const key = Array.isArray(v) ? v[0] : v;
  return FILTERS.find((f) => f.key === key) ?? FILTERS.find((f) => f.key === DEFAULT)!;
}

/** Jumlah chapter per filter dari hitungan per status. "aktif" tidak dihitung (null): bergantung waktu. */
export function countByFilter(byStatus: Record<string, number>): Record<FilterKey, number | null> {
  const total = Object.values(byStatus).reduce((a, b) => a + b, 0);
  const out = {} as Record<FilterKey, number | null>;
  for (const f of FILTERS) {
    if (f.key === "aktif") out[f.key] = null;
    else if (f.key === "semua") out[f.key] = total;
    else out[f.key] = (f.statuses ?? []).reduce((n, s) => n + (byStatus[s] ?? 0), 0);
  }
  return out;
}
