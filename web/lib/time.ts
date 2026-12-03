/**
 * Semua waktu ditampilkan dalam WIB (Jawa Barat). Tanpa `timeZone`, komponen server di Vercel memakai UTC.
 * Kolom DB `timestamptz`: nilai mutlak, jadi cukup diformat dengan zona ini (SQL: lihat `SQL_TIME_ZONE`).
 */
export const TIME_ZONE = "Asia/Jakarta";
export const SQL_TIME_ZONE = TIME_ZONE;

export function formatClock(d: Date): string {
  return d.toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", timeZone: TIME_ZONE });
}

export function formatDate(d: Date): string {
  return d.toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric", timeZone: TIME_ZONE });
}

export function formatDateTime(d: Date): string {
  return d.toLocaleString("id-ID", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: TIME_ZONE,
  });
}
