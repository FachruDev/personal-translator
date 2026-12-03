"""Pemeriksaan gambar hasil collect sebelum scan GPU (opsi chapter review="on", status needs_review).

Pemilik bisa menghapus halaman yang salah (iklan, halaman chapter lain, gambar rusak), lalu melanjutkan. Halaman
sisanya diberi nomor ulang 1..n. Kunci storage raw TIDAK diganti nama (tidak perlu unggah ulang): baris `pages`
menyimpan raw_key sendiri, dan tahap berikutnya (manifest GPU, clean/out, det.json) memakai `idx` yang baru.
"""

from __future__ import annotations

from .. import jobs
from ..storage import Storage
from . import context

MAX_DELETE = 2000


def review_pages(conn, st: Storage, chapter_id: str, delete: list[int], proceed: bool) -> dict:
    ch = conn.execute("SELECT id, owner_id, status FROM chapters WHERE id = %s", (chapter_id,)).fetchone()
    if not ch:
        raise jobs.PermanentError("chapter tidak ditemukan")
    if ch["status"] != jobs.REVIEW_STATUS:
        raise jobs.PermanentError(f"chapter tidak sedang menunggu diperiksa (status: {ch['status']})")
    if len(delete) > MAX_DELETE or not all(isinstance(i, int) and i > 0 for i in delete):
        raise jobs.PermanentError("daftar halaman yang dihapus tidak valid")
    pages = conn.execute("SELECT id, idx, raw_key, clean_key, out_key FROM pages WHERE chapter_id = %s ORDER BY idx",
                         (chapter_id,)).fetchall()
    gone = [p for p in pages if p["idx"] in set(delete)]
    keep = [p for p in pages if p["idx"] not in set(delete)]
    if len(gone) != len(set(delete)):
        raise jobs.PermanentError("ada nomor halaman yang tidak ada di chapter ini")
    if not keep:
        raise jobs.PermanentError("tidak bisa menghapus semua halaman (ulangi chapter dari collect bila perlu)")

    with conn.transaction():
        if gone:
            conn.execute("DELETE FROM pages WHERE id = ANY(%s)", ([p["id"] for p in gone],))
            # nomor ulang 1..n tanpa bentrok indeks unik (chapter_id, idx): geser ke negatif dulu
            conn.execute("UPDATE pages SET idx = -idx WHERE chapter_id = %s", (chapter_id,))
            with conn.cursor() as cur:
                cur.executemany("UPDATE pages SET idx = %s WHERE id = %s",
                                [(n, p["id"]) for n, p in enumerate(keep, 1)])
        conn.execute("UPDATE chapters SET page_count = %s, updated_at = now() WHERE id = %s", (len(keep), chapter_id))
        job = None
        if proceed:
            jobs.set_chapter_status(conn, chapter_id, "collected")
            job = jobs.enqueue(conn, ch["owner_id"], chapter_id, "detect")
        msg = f"diperiksa: {len(gone)} halaman dihapus, {len(keep)} tersisa"
        jobs.event(conn, msg + ("; lanjut ke scan GPU" if proceed else ""), job_id=job)

    for p in gone:  # objek storage halaman yang dihapus (setelah DB berhasil; gagal di sini hanya menyisakan sampah)
        for key in (p["raw_key"], p["clean_key"], p["out_key"]):
            if key:
                try:
                    st.delete(key)
                except Exception:  # noqa: BLE001
                    pass
    if gone:
        context.clear_work_dir(context.load(conn, chapter_id))  # nomor halaman berubah: cache lokal basi
    return {"deleted": len(gone), "pages": len(keep), "queued": bool(proceed)}
