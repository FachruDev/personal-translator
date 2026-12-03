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
          ? "bg-accent/15 text-accent"
          : "bg-surface-2 text-foreground";
  return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${tone}`}>{LABEL[status] ?? status}</span>;
}
