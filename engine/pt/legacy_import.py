"""`pt import-library`: pindahkan library lama (folder Google Drive/lokal) ke Neon DB + Object Storage.

Layout lama per chapter: <series>/ch-XXX/{manifest.json, raw/, clean/, det.json, id/, glm_cache.json}
dan <series>/glossary.json. Hasil terjemahan lama (id/) disimpan sebagai `out/` di storage.

Idempoten: objek yang sudah ada dengan ukuran sama tidak diunggah ulang; baris DB di-upsert.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

from . import db
from .storage import Storage, det_key, page_key
from .translate.regions import DEFAULT_TRANSLATE, page_regions, region_key, score_of

IMG_EXT = (".webp", ".jpg", ".jpeg", ".png", ".avif")
META_KEYS = ("collected_at", "seconds", "translated_pages", "translate_seconds", "translator", "glm_model",
             "glm_requests")


def _read_json(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def _images(d: Path) -> dict[int, Path]:
    if not d.is_dir():
        return {}
    return {int(p.stem): p for p in sorted(d.iterdir()) if p.suffix.lower() in IMG_EXT and p.stem.isdigit()}


def _source(manifest: dict) -> tuple[str | None, str | None, str | None]:
    """(source_url, source_site, source_slug) dari manifest lama."""
    src = manifest.get("source_url") or ""
    if src.startswith("http"):
        u = urlparse(src)
        parts = [p for p in u.path.split("/") if p]
        slug = parts[1] if len(parts) >= 2 and parts[0] in ("title", "manga", "manhwa", "manhua", "comic",
                                                            "series", "webtoon") else None
        return src, u.hostname, slug
    m = re.search(r"\(([a-z0-9.-]+\.[a-z]{2,})\)", src, re.I)  # "upload: x.zip (toonz.to)"
    return None, (m.group(1).lower() if m else None), None


def import_chapter(conn, st: Storage, owner: str, ch_dir: Path, glossary: dict, log=print) -> dict:
    m = _read_json(ch_dir / "manifest.json")
    slug, number = m["series"], Decimal(str(m["chapter"]))
    title = m.get("series_title") or slug
    source_url, site, source_slug = _source(m)

    raw, clean, out = _images(ch_dir / "raw"), _images(ch_dir / "clean"), _images(ch_dir / "id")
    det = _read_json(ch_dir / "det.json")
    cache = _read_json(ch_dir / "glm_cache.json", {}) or {}
    if not raw:
        raise RuntimeError(f"{ch_dir}: raw/ kosong")

    # 1. unggah gambar + det.json (paralel, idempoten)
    items = []
    for kind, imgs in (("raw", raw), ("clean", clean), ("out", out)):
        for idx, p in imgs.items():
            items.append((page_key(owner, slug, number, kind, idx, p.suffix.lower()), p))
    if det is not None:
        items.append((det_key(owner, slug, number), ch_dir / "det.json"))
    up = st.put_files(items)
    log(f"  storage: {up['uploaded']} diunggah, {up['skipped']} sudah ada")

    # 2. status setara di skema baru
    complete_out = bool(out) and set(out) == set(raw) and bool(cache)
    status = "published" if complete_out else ("detected" if det is not None and clean else "collected")
    meta = {k: m[k] for k in META_KEYS if k in m}
    meta.update(legacy_folder=m.get("folder"), imported_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if not source_url and m.get("source_url"):
        meta["import_source"] = m["source_url"]
    cats = set(glossary.get("translate") or DEFAULT_TRANSLATE)

    from PIL import Image

    sizes = {}
    for idx, p in raw.items():
        with Image.open(p) as im:
            sizes[idx] = im.size

    with conn.transaction():
        series_id = conn.execute(
            """INSERT INTO series (owner_id, slug, title, glossary) VALUES (%s, %s, %s, %s)
               ON CONFLICT (owner_id, slug) DO UPDATE SET title = EXCLUDED.title,
                 glossary = CASE WHEN EXCLUDED.glossary <> '{}'::jsonb THEN EXCLUDED.glossary ELSE series.glossary END,
                 updated_at = now()
               RETURNING id""",
            (owner, slug, title, json.dumps(glossary, ensure_ascii=False))).fetchone()["id"]
        if site:
            conn.execute("INSERT INTO series_sources (series_id, site, source_slug) VALUES (%s, %s, %s) "
                         "ON CONFLICT DO NOTHING", (series_id, site, source_slug or slug))
        chapter_id = conn.execute(
            """INSERT INTO chapters (series_id, owner_id, number, source_url, source_site, status, page_count, meta,
                                     published_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (series_id, number) DO UPDATE SET source_url = EXCLUDED.source_url,
                 source_site = EXCLUDED.source_site, status = EXCLUDED.status, page_count = EXCLUDED.page_count,
                 meta = chapters.meta || EXCLUDED.meta, published_at = EXCLUDED.published_at, error = NULL,
                 updated_at = now()
               RETURNING id""",
            (series_id, owner, number, source_url, site, status, len(raw), json.dumps(meta),
             m.get("updated_at") if status == "published" else None)).fetchone()["id"]

        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO pages (chapter_id, idx, width, height, bytes, raw_key, clean_key, out_key)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (chapter_id, idx) DO UPDATE SET width = EXCLUDED.width, height = EXCLUDED.height,
                     bytes = EXCLUDED.bytes, raw_key = EXCLUDED.raw_key, clean_key = EXCLUDED.clean_key,
                     out_key = EXCLUDED.out_key""",
                [(chapter_id, idx, sizes[idx][0], sizes[idx][1], p.stat().st_size,
                  page_key(owner, slug, number, "raw", idx, p.suffix.lower()),
                  page_key(owner, slug, number, "clean", idx, clean[idx].suffix.lower()) if idx in clean else None,
                  page_key(owner, slug, number, "out", idx, out[idx].suffix.lower()) if idx in out else None)
                 for idx, p in raw.items()])
        page_ids = {r["idx"]: r["id"] for r in conn.execute("SELECT id, idx FROM pages WHERE chapter_id = %s",
                                                            (chapter_id,))}

        rows, used = [], set()
        for page in sorted(det or {}):
            info, idx = det[page], int(page)
            for r in page_regions(page, info):
                c = cache.get(r["id"]) or {}
                if c:
                    used.add(r["id"])
                cat = c.get("cat")
                rows.append((page_ids[idx], region_key(idx, r["box"], r["label"]), int(r["id"].split("-")[1]),
                             r["box"], r["bubble"], r["label"], score_of(info, r["box"], r["label"]), cat,
                             c.get("en"), c.get("tr"),
                             c.get("tr_before_polish"), bool(c.get("polished")),
                             (cat in cats) if cat else None, meta.get("glm_model") if c else None))
        conn.execute("DELETE FROM regions WHERE page_id = ANY(%s)", (list(page_ids.values()),))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO regions (page_id, region_key, ord, bbox, bubble_bbox, label, score, category,
                                        source_text, translated_text, translated_before_polish, polished,
                                        translate, model)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""", rows)

    orphan = sorted(set(cache) - used)
    res = {"chapter": f"{slug}/{number}", "status": status, "pages": len(raw), "clean": len(clean),
           "out": len(out), "regions": len(rows), "cache_entries": len(cache), "cache_unmatched": orphan[:10],
           **up}
    log(f"  DB: {len(raw)} halaman, {len(rows)} region (cache {len(cache)}, tak terpasang {len(orphan)}), "
        f"status {status}")
    return res


def import_library(lib_dir: Path, only: list[str] | None = None, log=print) -> list[dict]:
    lib_dir = Path(lib_dir)
    st = Storage.from_settings()
    results = []
    conn = db.connect()
    try:
        owner = db.owner_id(conn)
        for series_dir in sorted(p for p in lib_dir.iterdir() if p.is_dir() and not p.name.startswith(("_", "."))):
            glossary = _read_json(series_dir / "glossary.json", {}) or {}
            for ch_dir in sorted(series_dir.glob("ch-*")):
                key = f"{series_dir.name}/{ch_dir.name}"
                if not (ch_dir / "manifest.json").exists() or (only and key not in only):
                    continue
                log(f"Impor {key}")
                results.append(import_chapter(conn, st, owner, ch_dir, glossary, log=log))
    finally:
        conn.close()
    return results
