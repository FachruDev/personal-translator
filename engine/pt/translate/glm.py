"""Tahap 2 per chapter: kelompokkan area teks, panggil GLM, lalu koreksi seluruh chapter.

Alur dan urutan identik dengan `process_chapter` di collector/glm_stage.py (D6), tetapi tanpa membaca/menulis
berkas: hasil disimpan di dict `cache` (bentuk sama dengan glm_cache.json lama: id -> {cat, en, tr, ...}) dan
setiap batch dilaporkan lewat `on_batch` agar pemanggil bisa langsung menyimpannya (ke DB) — jadi error di
tengah jalan tidak membuat permintaan yang sudah dibayar terulang.

Urutan `cache` penting: konteks awal diambil dari 10 entri terakhir, jadi pemanggil yang membangun cache dari DB
harus mengurutkannya per (halaman, urutan baca) — sama dengan urutan sisip saat run pertama.
"""

from __future__ import annotations

import time
from typing import Callable

from .llm import Usage, call_glm, polish

MAX_REGIONS_PER_CALL = 20
MAX_PAGES_PER_CALL = 8
PAUSE_BETWEEN_CALLS = 3.5  # batas 20 permintaan/menit


def make_batches(todo: list[dict], max_regions: int = MAX_REGIONS_PER_CALL,
                 max_pages: int = MAX_PAGES_PER_CALL) -> list[list[dict]]:
    """Kelompokkan per beberapa halaman (hemat kuota, konteks nyambung)."""
    batches, cur, cur_pages = [], [], set()
    for r in todo:
        if cur and (len(cur) >= max_regions or (r["page"] not in cur_pages and len(cur_pages) >= max_pages)):
            batches.append(cur)
            cur, cur_pages = [], set()
        cur.append(r)
        cur_pages.add(r["page"])
    if cur:
        batches.append(cur)
    return batches


def _noop(*_a) -> None:
    pass


def translate_chapter(pages: list[str], regions: dict[str, list[dict]], load_image: Callable[[str], object],
                      glossary: dict, cache: dict, usage: Usage, *, log=print, provider: str | None = None,
                      model: str | None = None, on_batch: Callable[[list[tuple[dict, dict]]], None] | None = None,
                      sleep=time.sleep, reasoning: str | None = None,
                      on_progress: Callable[[int, int, int, int], None] = _noop,
                      on_retry: Callable[[str], None] = _noop) -> int:
    """Terjemahkan area yang belum ada di `cache`. Mengembalikan jumlah permintaan.

    on_progress(permintaan_selesai, jumlah_permintaan, area_selesai, total_area) dipanggil di awal dan setelah
    setiap permintaan; on_retry(alasan) setiap kali satu permintaan diulang."""
    todo = [r for p in pages for r in regions[p] if r["id"] not in cache]
    batches = make_batches(todo)
    total = sum(len(regions[p]) for p in pages)
    done = total - len(todo)
    log(f"GLM: {len(todo)} area teks baru dalam {len(batches)} permintaan (cache: {len(cache)})")
    on_progress(0, len(batches), done, total)

    images: dict = {}
    context = [v.get("tr", "") for v in list(cache.values())[-10:]]
    for i, b in enumerate(batches, 1):
        for p in {r["page"] for r in b}:
            if p not in images:
                images[p] = load_image(p)
        t0 = time.time()
        res = call_glm(b, images, glossary, context, usage, log=log, provider=provider, model=model, sleep=sleep,
                       reasoning=reasoning, on_retry=on_retry)
        done_items = []
        for r, o in zip(b, res):
            cache[r["id"]] = {"cat": str(o.get("cat", "other")), "en": str(o.get("en", "")), "tr": str(o.get("tr", ""))}
            done_items.append((r, cache[r["id"]]))
        context = (context + [o.get("tr", "") for o in res])[-12:]
        if on_batch:
            on_batch(done_items)
        done += len(b)
        on_progress(i, len(batches), done, total)
        log(f"  permintaan {i}/{len(batches)}: {len(b)} area, {time.time() - t0:.0f} dtk")
        if i < len(batches):
            sleep(PAUSE_BETWEEN_CALLS)
    return len(batches)


def needs_polish(pages: list[str], cache: dict) -> bool:
    ps = set(pages)
    return any(not v.get("polished") for k, v in cache.items() if k.split("-")[0] in ps)


def polish_chapter(pages: list[str], regions: dict[str, list[dict]], glossary: dict, cache: dict, usage: Usage, *,
                   log=print, provider: str | None = None, model: str | None = None,
                   sleep=time.sleep, reasoning: str | None = None,
                   on_retry: Callable[[str], None] = _noop) -> list[str]:
    """Koreksi seluruh chapter. Mengubah `cache` di tempat; mengembalikan ID yang berubah/ditandai.

    Berbeda dari kode lama: area di chunk yang gagal dikoreksi TIDAK ditandai `polished`, sehingga bisa diulang.
    """
    items = [{"id": r["id"], "cat": cache[r["id"]]["cat"], "en": cache[r["id"]]["en"], "tr": cache[r["id"]]["tr"]}
             for p in pages for r in regions[p] if r["id"] in cache and cache[r["id"]].get("en")]
    t0 = time.time()
    changes, failed = polish(items, glossary, usage, log=log, provider=provider, model=model, sleep=sleep,
                             reasoning=reasoning, on_retry=on_retry)
    touched = []
    for k, ch in changes.items():
        old = cache[k].get("tr")
        cache[k].update(ch)
        if ch.get("tr") and ch["tr"] != old:
            cache[k]["tr_before_polish"] = old
    for p in pages:
        for r in regions[p]:
            if r["id"] in cache and r["id"] not in failed:
                cache[r["id"]]["polished"] = True
                touched.append(r["id"])
    msg = f"  koreksi: {len(changes)} balon diperbaiki dari {len(items)} ({time.time() - t0:.0f} dtk)"
    if failed:
        msg += f"; {len(failed)} balon gagal dikoreksi (akan diulang)"
    log(msg)
    return touched
