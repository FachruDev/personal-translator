"""Tahap collect: ambil gambar chapter dari situs, unggah raw ke storage, catat halaman."""

from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor

from ..collect import collect
from ..collect.adapters import adapter_for
from ..jobs import PermanentError, event
from ..progress import Progress
from ..storage import Storage
from . import stitch
from .context import ChapterCtx, clear_work_dir


def save_pages(conn, st: Storage, ctx: ChapterCtx, pages: list[tuple[int, bytes, str]], workers: int = 8) -> int:
    """Unggah halaman [(idx, data, ext)] ke storage lalu upsert baris pages. Mengembalikan jumlah halaman."""
    from PIL import Image

    def up(item):
        idx, data, ext = item
        key = ctx.key("raw", idx, ext)
        if st.size(key) != len(data):
            st.put_bytes(key, data)
        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
        return idx, key, len(data), w, h

    with ThreadPoolExecutor(workers) as ex:
        rows = list(ex.map(up, pages))
    # raw diganti dengan nama berkas yang sama -> cache lokal chapter (raw/clean) sudah basi
    clear_work_dir(ctx)
    # objek halaman lama di luar jumlah baru (mis. setelah jahit ulang) dihapus agar tidak jadi sampah
    for kind in ("raw", "clean", "out"):
        prefix = ctx.key(kind, 1).rsplit("/", 1)[0] + "/"
        for key in st.list_keys(prefix):
            stem = key.rsplit("/", 1)[-1].split(".")[0]
            if stem.isdigit() and int(stem) > len(rows):
                st.delete(key)
    with conn.transaction():
        conn.execute("DELETE FROM pages WHERE chapter_id = %s AND idx > %s", (ctx.id, len(rows)))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO pages (chapter_id, idx, width, height, bytes, raw_key)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (chapter_id, idx) DO UPDATE SET width = EXCLUDED.width, height = EXCLUDED.height,
                     bytes = EXCLUDED.bytes, raw_key = EXCLUDED.raw_key, clean_key = NULL, out_key = NULL""",
                [(ctx.id, idx, w, h, n, key) for idx, key, n, w, h in rows])
        conn.execute("UPDATE chapters SET page_count = %s, updated_at = now() WHERE id = %s", (len(rows), ctx.id))
    return len(rows)


def run(conn, st: Storage, ctx: ChapterCtx, job: dict, log=print) -> dict:
    if not ctx.source_url:
        raise PermanentError("chapter tidak punya source_url (impor folder/zip tidak lewat tahap collect)")
    adapter = adapter_for(ctx.source_url)
    prog = Progress(conn, job["id"], "collect", f"Mengambil gambar dari situs ({adapter.name})")
    res = collect(ctx.source_url, adapter=adapter, show_browser=bool(job["payload"].get("show_browser")), log=log)
    prog.set("collect_save", "Menyusun & mengunggah halaman", done=len(res.pages), unit="gambar")
    pages = stitch.apply([(p.index, p.data, p.ext) for p in res.pages])
    n = save_pages(conn, st, ctx, pages)
    title = (res.series_title or "").strip()
    if title and ctx.series_title == ctx.series_slug:  # judul seri masih tebakan dari slug -> pakai judul halaman
        conn.execute("UPDATE series SET title = %s, updated_at = now() WHERE id = %s", (title, ctx.series_id))
    event(conn, f"collect: {n} halaman dalam {res.seconds} dtk (adapter {res.adapter})", job_id=job["id"])
    return {"pages": n, "seconds": res.seconds, "adapter": res.adapter}
