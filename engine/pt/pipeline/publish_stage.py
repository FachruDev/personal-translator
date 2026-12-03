"""Tahap publish: render terjemahan ke setiap halaman, unggah `out/` ke storage, tandai chapter terbit.

Render terpisah dari translate supaya render ulang (ganti font/tata letak) cukup menjadwalkan ulang publish tanpa
memanggil GLM lagi.
"""

from __future__ import annotations

from PIL import Image

from ..jobs import event
from ..progress import Progress
from ..storage import Storage
from ..translate.regions import DEFAULT_TRANSLATE
from ..translate.render import encode_webp, render_page
from .context import ChapterCtx, clear_work_dir, load_det, local_image, page_name, prefetch
from .translate_stage import chapter_regions


def results_from_db(conn, ctx: ChapterCtx, regions: dict[str, list[dict]]) -> dict:
    rows = conn.execute(
        """SELECT r.page_id, r.region_key, r.category, r.translated_text FROM regions r
           JOIN pages p ON p.id = r.page_id WHERE p.chapter_id = %s""", (ctx.id,)).fetchall()
    by_key = {(row["page_id"], row["region_key"]): row for row in rows}
    out = {}
    for rs in regions.values():
        for r in rs:
            row = by_key.get((r["page_id"], r["key"]))
            if row and row["category"]:
                out[r["id"]] = {"cat": row["category"], "tr": row["translated_text"] or ""}
    return out


def run(conn, st: Storage, ctx: ChapterCtx, job: dict, log=print) -> dict:
    det = load_det(st, ctx)
    regions = chapter_regions(ctx, det)
    results = results_from_db(conn, ctx, regions)
    cats = set(ctx.glossary.get("translate") or DEFAULT_TRANSLATE)
    prog = Progress(conn, job["id"], "publish", "Mengunduh gambar untuk render")
    prefetch(st, ctx)
    done = 0
    for p in ctx.pages:
        prog.set("render", "Render & unggah halaman", done=done, total=len(ctx.pages), unit="halaman")
        name = page_name(p["idx"])
        raw = Image.open(local_image(st, ctx, p, "raw"))
        clean = Image.open(local_image(st, ctx, p, "clean")).convert("RGB") if p["clean_key"] else raw.convert("RGB")
        out = render_page(raw, clean, regions.get(name, []), results, cats)
        key = ctx.key("out", p["idx"])
        st.put_bytes(key, encode_webp(out), "image/webp")
        conn.execute("UPDATE pages SET out_key = %s WHERE id = %s", (key, p["id"]))
        done += 1
    clear_work_dir(ctx)
    event(conn, f"publish: {done} halaman dirender & diunggah", job_id=job["id"])
    log(f"publish: {done} halaman")
    return {"pages": done}
