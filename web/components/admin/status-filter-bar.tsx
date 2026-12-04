import Link from "next/link";

import { FILTERS, type FilterKey } from "@/lib/status-filter";

/** Chip filter daftar chapter (link biasa: filter ada di URL, ikut tersimpan saat halaman menyegarkan diri). */
export function StatusFilterBar({ active, counts }: { active: FilterKey; counts: Record<FilterKey, number | null> }) {
  return (
    <nav aria-label="Filter status chapter" className="flex flex-wrap gap-2">
      {FILTERS.map((f) => {
        const on = f.key === active;
        const n = counts[f.key];
        const urgent = f.key === "perlu" && (n ?? 0) > 0;
        return (
          <Link
            key={f.key}
            href={f.key === "aktif" ? "/admin" : `/admin?f=${f.key}`}
            scroll={false}
            aria-current={on ? "page" : undefined}
            className={`flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition ${
              on
                ? "border-foreground bg-foreground text-background"
                : urgent
                  ? "border-danger/50 text-danger hover:bg-danger/10"
                  : "border-border text-foreground hover:bg-surface-2"
            }`}
          >
            {f.label}
            {n !== null ? (
              <span
                className={`rounded-full px-1.5 tabular-nums ${on ? "bg-black/10" : "bg-surface-3 text-muted"}`}
              >
                {n}
              </span>
            ) : null}
          </Link>
        );
      })}
    </nav>
  );
}
