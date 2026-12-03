"""Tahap translate: sinkronkan region dari det.json ke DB, terjemahkan yang belum ada (GLM), lalu koreksi chapter.

Cache terjemahan = tabel `regions` dengan kunci stabil (D7). Setiap batch GLM langsung disimpan, jadi error di
tengah jalan tidak membuat permintaan yang sudah dibayar terulang.
"""

from __future__ import annotations

import psycopg
from PIL import Image

from ..jobs import event
from ..progress import Progress
from ..storage import Storage
from ..translate.glm import needs_polish, polish_chapter, translate_chapter
from ..translate.llm import PRICES, Usage, settings
from ..translate.regions import DEFAULT_TRANSLATE, page_regions, region_key, score_of
from .context import ChapterCtx, load_det, local_image, page_name


def chapter_regions(ctx: ChapterCtx, det: dict) -> dict[str, list[dict]]:
    """Region per halaman (format page_regions: id "<hal>-<n>", box, bubble, shared) + 'key' dan 'page_id'."""
    page_ids = {p["idx"]: p["id"] for p in ctx.pages}
    regions = {}
    for page in sorted(det):
        idx = int(page)
        if idx not in page_ids:
            raise RuntimeError(f"{ctx.label}: det.json memuat halaman {page} yang tidak ada di tabel pages")
        rs = page_regions(page, det[page])
        for r in rs:
            r["key"] = region_key(idx, r["box"], r["label"])
            r["page_id"] = page_ids[idx]
        regions[page] = rs
    return regions


def sync_regions(conn, ctx: ChapterCtx, det: dict, regions: dict[str, list[dict]]) -> None:
    """Upsert struktur region (posisi, urutan, balon); terjemahan yang sudah ada dipertahankan."""
    rows, keys = [], []
    for page, rs in regions.items():
        info = det[page]
        for r in rs:
            rows.append((r["page_id"], r["key"], int(r["id"].split("-")[1]), r["box"], r["bubble"], r["label"],
                         score_of(info, r["box"], r["label"])))
            keys.append(r["key"])
    page_ids = [p["id"] for p in ctx.pages]
    with conn.transaction():
        conn.execute("DELETE FROM regions WHERE page_id = ANY(%s) AND NOT (region_key = ANY(%s))", (page_ids, keys))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO regions (page_id, region_key, ord, bbox, bubble_bbox, label, score)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (page_id, region_key) DO UPDATE SET ord = EXCLUDED.ord, bbox = EXCLUDED.bbox,
                     bubble_bbox = EXCLUDED.bubble_bbox, label = EXCLUDED.label, score = EXCLUDED.score""", rows)


def load_cache(conn, ctx: ChapterCtx, regions: dict[str, list[dict]]) -> dict:
    """Cache bentuk glm_cache.json lama dari DB, URUT (halaman, urutan baca) — sama dengan urutan run pertama."""
    rows = conn.execute(
        """SELECT r.page_id, r.region_key, r.category, r.source_text, r.translated_text,
                  r.translated_before_polish, r.polished
           FROM regions r JOIN pages p ON p.id = r.page_id
           WHERE p.chapter_id = %s AND r.category IS NOT NULL""", (ctx.id,)).fetchall()
    by_key = {(row["page_id"], row["region_key"]): row for row in rows}
    cache = {}
    for page in sorted(regions):
        for r in regions[page]:
            row = by_key.get((r["page_id"], r["key"]))
            if not row:
                continue
            v = {"cat": row["category"], "en": row["source_text"] or "", "tr": row["translated_text"] or ""}
            if row["translated_before_polish"] is not None:
                v["tr_before_polish"] = row["translated_before_polish"]
            if row["polished"]:
                v["polished"] = True
            cache[r["id"]] = v
    return cache


def record_usage(conn, ctx: ChapterCtx, job: dict, usage: Usage, provider: str, model: str, start: int) -> int:
    """Simpan pemakaian token permintaan baru (sejak indeks `start`) ke tabel usage."""
    price = PRICES.get(model)
    new = usage.calls[start:]
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO usage (owner_id, job_id, provider, model, input_tokens, output_tokens, cost_usd)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            [(ctx.owner_id, job["id"], provider, model, c["prompt_tokens"], c["completion_tokens"],
              round(c["prompt_tokens"] / 1e6 * price[0] + c["completion_tokens"] / 1e6 * price[1], 5) if price else None)
             for c in new])
    return len(usage.calls)


def run(conn, st: Storage, ctx: ChapterCtx, job: dict, log=print) -> dict:
    cfg = settings()
    provider = job["payload"].get("provider") or cfg["provider"]
    model = job["payload"].get("model") or cfg["glm_model"]
    # urutan: payload job > opsi chapter > config/engine.json; None = default (hasil 9/10)
    reasoning = job["payload"].get("reasoning") or ctx.option("reasoning") or cfg.get("reasoning")
    cats = set(ctx.glossary.get("translate") or DEFAULT_TRANSLATE)
    prog = Progress(conn, job["id"], "translate", "Menyiapkan terjemahan")

    det = load_det(st, ctx)
    regions = chapter_regions(ctx, det)
    sync_regions(conn, ctx, det, regions)
    cache = load_cache(conn, ctx, regions)
    pages = sorted(det)
    by_name = {page_name(p["idx"]): p for p in ctx.pages}
    by_id = {r["id"]: r for rs in regions.values() for r in rs}
    usage = Usage()
    recorded = 0

    def save(items: list[tuple[dict, dict]], polished: bool = False) -> None:
        nonlocal recorded
        with conn.transaction():
            with conn.cursor() as cur:
                cur.executemany(
                    """UPDATE regions SET category = %s, source_text = %s, translated_text = %s,
                              translated_before_polish = %s, polished = %s, translate = %s, model = %s,
                              updated_at = now()
                       WHERE page_id = %s AND region_key = %s""",
                    [(v["cat"], v["en"], v["tr"], v.get("tr_before_polish"), bool(v.get("polished")),
                      v["cat"] in cats, model, r["page_id"], r["key"]) for r, v in items])
            recorded = record_usage(conn, ctx, job, usage, provider, model, recorded)

    def on_progress(i: int, n: int, done: int, total: int) -> None:
        prog.set("translate", "Menerjemahkan (GLM)", force=True, done=done, total=total, unit="area teks",
                 step=f"permintaan {i}/{n}" if n else "semua sudah ada di cache")

    load_image = lambda p: Image.open(local_image(st, ctx, by_name[p], "raw")).convert("RGB")  # noqa: E731
    n_req = translate_chapter(pages, regions, load_image, ctx.glossary, cache, usage, log=log,
                              provider=provider, model=model, on_batch=save, reasoning=reasoning,
                              on_progress=on_progress, on_retry=prog.retry)
    polished = 0
    if cfg.get("polish", True) and needs_polish(pages, cache):
        prog.set("polish", "Koreksi akhir seluruh chapter (GLM)")
        try:
            touched = polish_chapter(pages, regions, ctx.glossary, cache, usage, log=log,
                                     provider=provider, model=model, reasoning=reasoning, on_retry=prog.retry)
            save([(by_id[i], cache[i]) for i in touched])
            polished = sum(1 for i in touched if cache[i].get("tr_before_polish") is not None)
        except psycopg.Error:
            raise  # masalah database bukan "koreksi gagal": biarkan job diulang
        except Exception as e:  # noqa: BLE001  (sama seperti kode lama: koreksi gagal tidak menggagalkan chapter)
            log(f"  koreksi dilewati: {type(e).__name__}: {str(e)[:150]}")
            event(conn, f"translate: koreksi dilewati ({type(e).__name__})", job_id=job["id"], level="warn")
    if usage.calls[recorded:]:
        recorded = record_usage(conn, ctx, job, usage, provider, model, recorded)

    summary = {"regions": sum(len(v) for v in regions.values()), "requests": n_req, "model": model,
               "polished_changed": polished, "usage": usage.as_dict(model)}
    event(conn, f"translate: {summary['regions']} region, {usage.requests} permintaan, "
                f"biaya ${usage.cost_usd(model) or 0:.4f}", job_id=job["id"])
    return summary
