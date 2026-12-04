"""Aksi tingkat atas yang dipakai bersama oleh CLI (`pt …`) dan server MCP (Claude). Tidak ada logika di lapisan
CLI/MCP: keduanya hanya memanggil fungsi di sini (docs/worker-design.md §9)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from . import config, db, jobs
from .pipeline import intake
from .pipeline.context import find_chapter, reset_translations, set_option
from .signals import wake

STAGES = ("collect", "detect", "translate", "publish")
GLOSSARY_KEYS = {"names": list, "style": str, "terms": dict, "notes": str, "translate": list}


def _err(e: BaseException) -> str:
    return config.redact(f"{type(e).__name__}: {e}")


def _apply_options(conn, chapter_id, reasoning: str | None = None, gpu: str | None = None,
                   review: bool | None = None) -> None:
    """Opsi per chapter dari permintaan. None = tidak diubah; "default" = kembali ke bawaan engine.json."""
    if reasoning:
        set_option(conn, chapter_id, "reasoning", reasoning)
    if gpu:
        set_option(conn, chapter_id, "gpu", gpu)
    if review is not None:
        set_option(conn, chapter_id, "review", "on" if review else None)


def add_urls(urls: list[str], series: str | None = None, chapter: str | None = None, force: bool = False,
             reasoning: str | None = None, gpu: str | None = None, review: bool | None = None) -> list[dict]:
    if (series or chapter) and len(urls) > 1:
        raise ValueError("series/chapter hanya boleh untuk satu URL")
    import psycopg

    out = []
    conn = db.connect()
    try:
        for u in urls:
            for attempt in (1, 2):
                try:
                    r = intake.add_url(conn, u, series, chapter, force=force)
                    if r.get("chapter_id"):
                        _apply_options(conn, r["chapter_id"], reasoning, gpu, review)
                    out.append(r)
                    break
                except psycopg.OperationalError as e:
                    # Koneksi DB putus di tengah daftar (mis. Neon baru bangun): sambung ulang lalu coba URL ini
                    # sekali lagi. Dulu koneksi mati dipakai terus sehingga semua URL sisanya ikut gagal
                    # (4 Des: 39 dari 41 link).
                    try:
                        conn.close()
                    except Exception:  # noqa: BLE001
                        pass
                    conn = db.connect()
                    if attempt == 2:
                        out.append({"url": u, "error": _err(e)})
                except Exception as e:  # noqa: BLE001  (satu URL salah tidak menghentikan yang lain)
                    out.append({"url": u, "error": _err(e)})
                    break
    finally:
        conn.close()
    wake()
    return out


def import_local(path: str, series: str, chapter: str, title: str | None = None, site: str | None = None,
                 reasoning: str | None = None, gpu: str | None = None, review: bool | None = None,
                 log=print) -> dict:
    from .storage import Storage

    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"tidak ada: {p}")
    conn = db.connect()
    try:
        r = intake.add_local(conn, Storage.from_settings(), p, series, chapter, title=title, site=site, log=log,
                             review=bool(review))
        _apply_options(conn, r["chapter_id"], reasoning, gpu, review)
    finally:
        conn.close()
    wake()
    return r


def retry(chapter_ref: str, stage: str = "collect", reasoning: str | None = None, fresh: bool = False,
          chapter_id: str | None = None, gpu: str | None = None) -> dict:
    """Ulangi chapter "<seri>/<nomor>" (atau langsung `chapter_id`, dipakai permintaan dari web)."""
    if stage not in STAGES:
        raise ValueError(f"tahap tidak dikenal: {stage}")
    if fresh and stage == "publish":
        raise ValueError("fresh hanya untuk tahap translate atau sebelumnya")
    conn = db.connect()
    try:
        cid = chapter_id or find_chapter(conn, chapter_ref)
        _apply_options(conn, cid, reasoning, gpu)
        cleared = reset_translations(conn, cid) if fresh else 0
        job = jobs.retry_chapter(conn, cid, db.owner_id(conn), stage)
    finally:
        conn.close()
    wake()
    return {"chapter": chapter_ref, "from": stage, "queued": bool(job), "translations_cleared": cleared,
            "reasoning": reasoning or "(tidak diubah)"}


def review(chapter_ref: str, delete: list[int] | None = None, proceed: bool = True,
           chapter_id: str | None = None) -> dict:
    """Chapter yang menunggu diperiksa (needs_review): hapus halaman `delete` (nomor halaman), lalu bila proceed
    lanjutkan ke scan GPU. Dipakai MCP (`<seri>/<nomor>`) dan permintaan web (`chapter_id`)."""
    from .pipeline.review import review_pages
    from .storage import Storage

    conn = db.connect()
    try:
        cid = chapter_id or find_chapter(conn, chapter_ref)
        res = review_pages(conn, Storage.from_settings(), cid, list(delete or []), proceed)
    finally:
        conn.close()
    if proceed:
        wake()
    return res


def verify_site(url: str) -> dict:
    """Buka browser TAMPIL; pemilik sendiri yang menyelesaikan verifikasi anti-bot. Lalu ulangi chapter-nya."""
    from .collect.browser import open_for_verification

    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError("bukan URL http(s)")
    if not open_for_verification(url, log=lambda m: None):
        return {"ok": False, "note": "verifikasi belum selesai (waktu habis)"}
    host = urlparse(url).hostname
    conn = db.connect()
    try:
        owner = db.owner_id(conn)
        rows = conn.execute("SELECT id FROM chapters WHERE status = 'needs_verification' AND source_site = %s",
                            (host,)).fetchall()
        for r in rows:
            jobs.retry_chapter(conn, r["id"], owner, "collect")
    finally:
        conn.close()
    wake()
    return {"ok": True, "site": host, "requeued": len(rows)}


def library() -> list[dict]:
    from .storage import chapter_number_str

    conn = db.connect()
    try:
        rows = conn.execute(
            """SELECT s.slug, s.title, c.number, c.status, c.page_count, c.published_at
               FROM series s LEFT JOIN chapters c ON c.series_id = s.id ORDER BY s.slug, c.number""").fetchall()
    finally:
        conn.close()
    out: dict[str, dict] = {}
    for r in rows:
        s = out.setdefault(r["slug"], {"series": r["slug"], "title": r["title"], "chapters": []})
        if r["number"] is not None:
            s["chapters"].append({"chapter": chapter_number_str(r["number"]), "status": r["status"],
                                  "pages": r["page_count"]})
    return list(out.values())


def glossary_get(series: str) -> dict:
    conn = db.connect()
    try:
        row = conn.execute("SELECT glossary FROM series WHERE slug = %s", (series,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise LookupError(f"seri tidak ditemukan: {series}")
    return row["glossary"] or {}


def glossary_set(series: str, glossary: dict) -> dict:
    """Ganti glosarium seri. Kunci yang dikenal: names, style, terms, notes, translate."""
    import json

    from .translate.regions import CATEGORIES

    for k, v in glossary.items():
        if k not in GLOSSARY_KEYS:
            raise ValueError(f"kunci glosarium tidak dikenal: {k} (boleh: {', '.join(GLOSSARY_KEYS)})")
        if not isinstance(v, GLOSSARY_KEYS[k]):
            raise ValueError(f"{k} harus {GLOSSARY_KEYS[k].__name__}")
    bad = [c for c in glossary.get("translate", []) if c not in CATEGORIES]
    if bad:
        raise ValueError(f"kategori tidak dikenal: {bad}")
    if len(json.dumps(glossary)) > 20_000:
        raise ValueError("glosarium terlalu besar (maks 20 KB)")
    conn = db.connect()
    try:
        row = conn.execute("UPDATE series SET glossary = %s, updated_at = now() WHERE slug = %s RETURNING slug",
                           (json.dumps(glossary, ensure_ascii=False), series)).fetchone()
    finally:
        conn.close()
    if not row:
        raise LookupError(f"seri tidak ditemukan: {series}")
    return {"series": series, "keys": sorted(glossary)}
