"""Hapus halaman chapter: pemeriksaan sebelum scan GPU (opsi review="on", status needs_review) dan pembersihan
halaman iklan scanlator dari chapter yang sudah jadi.

Halaman sisanya diberi nomor ulang 1..n. Kunci storage TIDAK diganti nama (tidak perlu unggah ulang): baris `pages`
menyimpan raw/clean/out_key sendiri. Yang memakai nomor halaman ikut disesuaikan agar tahap ulang (translate/publish)
tetap cocok: `regions.region_key` ("<idx>:...") dan det.json (kunci "001", "002", ...).
"""

from __future__ import annotations

import json

from .. import jobs
from ..storage import Storage
from . import context

MAX_DELETE = 2000


def remove_pages(conn, st: Storage, chapter_id: str, delete: list[int]) -> dict:
    """Hapus halaman `delete` (nomor idx) dari chapter apa pun statusnya, lalu nomori ulang 1..n."""
    if not delete or len(delete) > MAX_DELETE or not all(isinstance(i, int) and i > 0 for i in delete):
        raise jobs.PermanentError("daftar halaman yang dihapus tidak valid")
    pages = conn.execute("SELECT id, idx, raw_key, clean_key, out_key FROM pages WHERE chapter_id = %s ORDER BY idx",
                         (chapter_id,)).fetchall()
    drop = set(delete)
    gone = [p for p in pages if p["idx"] in drop]
    keep = [p for p in pages if p["idx"] not in drop]
    if len(gone) != len(drop):
        raise jobs.PermanentError("ada nomor halaman yang tidak ada di chapter ini")
    if not keep:
        raise jobs.PermanentError("tidak bisa menghapus semua halaman (ulangi chapter dari collect bila perlu)")
    renum = {p["idx"]: n for n, p in enumerate(keep, 1)}
    ctx = context.load(conn, chapter_id)
    try:
        det = json.loads(st.get_bytes(ctx.det_key))
    except Exception:  # noqa: BLE001  (belum ada det.json, mis. sebelum scan GPU)
        det = None

    with conn.transaction():
        conn.execute("DELETE FROM pages WHERE id = ANY(%s)", ([p["id"] for p in gone],))
        # nomor ulang tanpa bentrok indeks unik (chapter_id, idx): geser ke negatif dulu
        conn.execute("UPDATE pages SET idx = -idx WHERE chapter_id = %s", (chapter_id,))
        with conn.cursor() as cur:
            cur.executemany("UPDATE pages SET idx = %s WHERE id = %s", [(renum[p["idx"]], p["id"]) for p in keep])
        # region_key diawali nomor halaman -> samakan dengan nomor baru
        conn.execute("""UPDATE regions r SET region_key = p.idx || substr(r.region_key, strpos(r.region_key, ':'))
                        FROM pages p WHERE p.id = r.page_id AND p.chapter_id = %s""", (chapter_id,))
        conn.execute("UPDATE chapters SET page_count = %s, updated_at = now() WHERE id = %s", (len(keep), chapter_id))
        if det is not None:  # di dalam transaksi: gagal tulis -> DB ikut dibatalkan
            new = {context.page_name(renum[int(k)]): v for k, v in det.items() if int(k) in renum}
            st.put_bytes(ctx.det_key, json.dumps(new).encode("utf-8"), "application/json")

    for p in gone:  # objek storage halaman yang dihapus (setelah DB berhasil; gagal di sini hanya menyisakan sampah)
        for key in (p["raw_key"], p["clean_key"], p["out_key"]):
            if key:
                try:
                    st.delete(key)
                except Exception:  # noqa: BLE001
                    pass
    context.clear_work_dir(ctx)  # nomor halaman berubah: cache lokal basi
    return {"deleted": len(gone), "pages": len(keep)}


def review_pages(conn, st: Storage, chapter_id: str, delete: list[int], proceed: bool) -> dict:
    ch = conn.execute("SELECT id, owner_id, status FROM chapters WHERE id = %s", (chapter_id,)).fetchone()
    if not ch:
        raise jobs.PermanentError("chapter tidak ditemukan")
    if ch["status"] != jobs.REVIEW_STATUS:
        raise jobs.PermanentError(f"chapter tidak sedang menunggu diperiksa (status: {ch['status']})")
    res = remove_pages(conn, st, chapter_id, delete) if delete else         {"deleted": 0, "pages": conn.execute("SELECT count(*) AS n FROM pages WHERE chapter_id = %s",
                                             (chapter_id,)).fetchone()["n"]}
    with conn.transaction():
        job = None
        if proceed:
            jobs.set_chapter_status(conn, chapter_id, "collected")
            job = jobs.enqueue(conn, ch["owner_id"], chapter_id, "detect")
        msg = f"diperiksa: {res['deleted']} halaman dihapus, {res['pages']} tersisa"
        jobs.event(conn, msg + ("; lanjut ke scan GPU" if proceed else ""), job_id=job)
    return {**res, "queued": bool(proceed)}
