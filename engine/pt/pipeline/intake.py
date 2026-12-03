"""Penerimaan chapter baru: dari URL (antrekan collect) atau dari folder/zip gambar (langsung ke detect)."""

from __future__ import annotations

import io
import json
import re
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

from .. import db
from ..collect.adapters import adapter_for
from ..collect.urls import UnsafeUrl, assert_public_http_url, slugify, source_slug
from ..jobs import REVIEW_STATUS, PermanentError, enqueue, event
from ..storage import Storage
from . import context, stitch
from .collect_stage import save_pages

IMG_EXT = (".webp", ".jpg", ".jpeg", ".png", ".avif")
MIN_PAGE_SIDE = 400  # sama dengan collector: gambar kecil (thumbnail/ikon) bukan halaman
MAX_ZIP_ENTRIES = 1000
MAX_ZIP_TOTAL = 1_500_000_000  # total isi zip (tak terkompresi)


def _number(raw) -> Decimal:
    try:
        n = Decimal(str(raw))
    except InvalidOperation:
        raise PermanentError(f"nomor chapter tidak valid: {raw!r}") from None
    if n < 0 or n != n.quantize(Decimal("0.01")):
        raise PermanentError(f"nomor chapter tidak valid: {raw!r}")
    return n


def find_or_create_series(conn, owner: str, slug: str, site: str | None, src_slug: str | None,
                          title: str | None = None) -> str:
    if site and src_slug:
        row = conn.execute("""SELECT s.id FROM series_sources ss JOIN series s ON s.id = ss.series_id
                              WHERE ss.site = %s AND ss.source_slug = %s AND s.owner_id = %s""",
                           (site, src_slug, owner)).fetchone()
        if row:
            return str(row["id"])
    row = conn.execute(
        """INSERT INTO series (owner_id, slug, title) VALUES (%s, %s, %s)
           ON CONFLICT (owner_id, slug) DO UPDATE SET updated_at = now() RETURNING id""",
        (owner, slug, title or slug)).fetchone()
    if site:
        conn.execute("INSERT INTO series_sources (series_id, site, source_slug) VALUES (%s, %s, %s) "
                     "ON CONFLICT DO NOTHING", (row["id"], site, src_slug or slug))
    return str(row["id"])


def upsert_chapter(conn, owner: str, series_id: str, number: Decimal, source_url: str | None,
                   site: str | None) -> tuple[str, str]:
    """(chapter_id, status lama atau 'new')."""
    row = conn.execute("SELECT id, status FROM chapters WHERE series_id = %s AND number = %s",
                       (series_id, number)).fetchone()
    if row:
        return str(row["id"]), row["status"]
    row = conn.execute(
        """INSERT INTO chapters (series_id, owner_id, number, source_url, source_site, status)
           VALUES (%s, %s, %s, %s, %s, 'queued') RETURNING id""",
        (series_id, owner, number, source_url, site)).fetchone()
    return str(row["id"]), "new"


def add_url(conn, url: str, series: str | None = None, chapter: str | None = None, force: bool = False) -> dict:
    """Daftarkan satu URL chapter dan antrekan job collect."""
    owner = db.owner_id(conn)
    url = url.strip()
    try:
        assert_public_http_url(url)
    except UnsafeUrl as e:
        raise PermanentError(str(e)) from None
    adapter = adapter_for(url)
    ref = adapter.parse(url) if not (series and chapter) else None
    slug = slugify(series) if series else ref.series
    number = _number(chapter if chapter else ref.chapter)
    site = urlparse(url).hostname
    with conn.transaction():
        series_id = find_or_create_series(conn, owner, slug, site, source_slug(url))
        chapter_id, old = upsert_chapter(conn, owner, series_id, number, url, site)
        if old == "published" and not force:
            return {"url": url, "chapter_id": chapter_id, "status": "published", "queued": False,
                    "note": "sudah terbit (pakai --force untuk mengulang)"}
        if old != "new":
            conn.execute("UPDATE chapters SET source_url = %s, source_site = %s WHERE id = %s",
                         (url, site, chapter_id))
            # halaman akan diganti -> tahap lanjutan yang masih aktif untuk halaman lama dibatalkan
            conn.execute("""UPDATE jobs SET status = 'cancelled', finished_at = now(), locked_until = NULL
                            WHERE chapter_id = %s AND kind <> 'collect'
                              AND status IN ('queued', 'running', 'paused', 'blocked', 'needs_verification')""",
                         (chapter_id,))
        job = enqueue(conn, owner, chapter_id, "collect")
        if job:
            event(conn, f"ditambahkan dari {url}", job_id=job)
    return {"url": url, "chapter_id": chapter_id, "series": slug, "chapter": str(number),
            "adapter": adapter.name, "queued": bool(job), "previous_status": old}


def _natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _read_images(src: Path) -> list[tuple[str, bytes]]:
    """Gambar dari folder atau zip, urut nama secara natural (Page_2 sebelum Page_10)."""
    items = []
    if src.is_dir():
        for p in src.iterdir():
            if p.is_file() and p.suffix.lower() in IMG_EXT and p.stat().st_size <= 40_000_000:
                items.append((p.name, p.read_bytes()))
    elif zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as z:
            entries = [i for i in z.infolist()
                       if not i.is_dir() and Path(i.filename).suffix.lower() in IMG_EXT]
            # batas zip bomb (audit web M4): jumlah berkas, ukuran total & rasio kompresi
            if len(entries) > MAX_ZIP_ENTRIES:
                raise PermanentError(f"zip berisi lebih dari {MAX_ZIP_ENTRIES} gambar")
            total = sum(i.file_size for i in entries)
            if total > MAX_ZIP_TOTAL:
                raise PermanentError(f"isi zip lebih dari {MAX_ZIP_TOTAL // 1_000_000} MB")
            for info in entries:
                if info.file_size > 40_000_000 or info.file_size > 50 * max(1, info.compress_size):
                    continue
                items.append((Path(info.filename).name, z.read(info)))
    else:
        raise PermanentError(f"bukan folder atau zip: {src}")
    return sorted(items, key=lambda x: _natural_key(x[0]))


def add_local(conn, st: Storage, src: Path, series: str, chapter: str, title: str | None = None,
              site: str | None = None, log=print, review: bool = False) -> dict:
    """Impor gambar chapter dari folder/zip (situs yang tidak bisa diambil otomatis), langsung antre detect.
    review=True: berhenti di status needs_review sampai pemilik memeriksa gambarnya."""
    from PIL import Image

    owner = db.owner_id(conn)
    number = _number(chapter)
    pages, skipped = [], []
    for name, data in _read_images(Path(src)):
        with Image.open(io.BytesIO(data)) as im:
            if max(im.size) < MIN_PAGE_SIDE:
                skipped.append(name)
                continue
        pages.append((len(pages) + 1, data, Path(name).suffix.lower().replace(".jpeg", ".jpg")))
    if not pages:
        raise PermanentError(f"tidak ada gambar halaman di {src}")
    slug = slugify(series)
    with conn.transaction():
        series_id = find_or_create_series(conn, owner, slug, site, slug if site else None, title)
        chapter_id, old = upsert_chapter(conn, owner, series_id, number, None, site)
        conn.execute("UPDATE chapters SET meta = meta || %s::jsonb WHERE id = %s",
                     (json.dumps({"import_source": f"lokal: {Path(src).name}"}), chapter_id))
    ctx = context.load(conn, chapter_id)
    n = save_pages(conn, st, ctx, stitch.apply(pages))
    with conn.transaction():
        conn.execute("UPDATE chapters SET status = %s, updated_at = now() WHERE id = %s",
                     (REVIEW_STATUS if review else "collected", chapter_id))
        job = None if review else enqueue(conn, owner, chapter_id, "detect")
        event(conn, f"diimpor dari {Path(src).name}: {n} halaman, {len(skipped)} gambar kecil dilewati"
                    + ("; menunggu diperiksa pemilik" if review else ""), job_id=job)
    log(f"{slug}/{number}: {n} halaman diimpor ({len(skipped)} gambar kecil dilewati)")
    return {"chapter_id": chapter_id, "series": slug, "chapter": str(number), "pages": n, "skipped": skipped,
            "queued": bool(job), "previous_status": old}
