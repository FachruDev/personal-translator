const LABEL: Record<string, string> = {
  queued: "antre",
  collecting: "mengambil",
  collected: "terambil",
  needs_review: "perlu diperiksa",
  detecting: "deteksi (GPU)",
  detected: "terdeteksi",
  translating: "menerjemah",
  translated: "diterjemah",
  publishing: "merender",
  published: "terbit",
  failed: "gagal",
  paused: "dijeda",
  blocked: "terblokir",
  needs_verification: "perlu verifikasi",
  done: "selesai",
  running: "berjalan",
  cancelled: "dibatalkan",
};

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === "published" || status === "done"
      ? "bg-success/15 text-success"
      : ["failed", "blocked", "needs_verification"].includes(status)
        ? "bg-danger/15 text-danger"
        : status === "paused" || status === "needs_review"
          ? "bg-warning/15 text-warning"
          : "bg-surface-3 text-muted";
  return <span className={`inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${tone}`}>{LABEL[status] ?? status}</span>;
}
