"""Data satu chapter untuk tahap pipeline: baris DB + akses gambar lewat cache lokal (WORK_DIR)."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..storage import Storage, det_key, page_key


@dataclass
class ChapterCtx:
    id: str
    owner_id: str
    series_id: str
    series_slug: str
    series_title: str
    number: object
    source_url: str | None
    glossary: dict
    meta: dict = field(default_factory=dict)
    pages: list[dict] = field(default_factory=list)  # baris pages, urut idx

    def option(self, key: str):
        """Opsi per chapter (chapters.meta.options), mis. reasoning."""
        return (self.meta.get("options") or {}).get(key)

    @property
    def label(self) -> str:
        from ..storage import chapter_number_str

        return f"{self.series_slug}/{chapter_number_str(self.number)}"

    def key(self, kind: str, idx: int, ext: str = ".webp") -> str:
        return page_key(self.owner_id, self.series_slug, self.number, kind, idx, ext)

    @property
    def det_key(self) -> str:
        return det_key(self.owner_id, self.series_slug, self.number)

    @property
    def work_dir(self) -> Path:
        return config.settings().work_dir / str(self.id)


def load(conn, chapter_id) -> ChapterCtx:
    r = conn.execute(
        """SELECT c.id, c.owner_id, c.series_id, c.number, c.source_url, c.meta, s.slug, s.title, s.glossary
           FROM chapters c JOIN series s ON s.id = c.series_id WHERE c.id = %s""", (chapter_id,)).fetchone()
    if not r:
        raise LookupError(f"chapter {chapter_id} tidak ada")
    ctx = ChapterCtx(id=str(r["id"]), owner_id=str(r["owner_id"]), series_id=str(r["series_id"]),
                     series_slug=r["slug"], series_title=r["title"], number=r["number"],
                     source_url=r["source_url"], glossary=r["glossary"] or {}, meta=r["meta"] or {})
    ctx.pages = conn.execute("SELECT * FROM pages WHERE chapter_id = %s ORDER BY idx", (chapter_id,)).fetchall()
    return ctx


def find_chapter(conn, ref: str) -> str:
    """'<series_slug>/<nomor>' (nomor boleh "ch-015", "15", "15.5") -> chapter id."""
    from decimal import Decimal, InvalidOperation

    slug, _, num = ref.strip().strip("/").partition("/")
    try:
        number = Decimal(num.lower().removeprefix("ch-"))
    except InvalidOperation:
        raise ValueError(f"format chapter: <seri>/<nomor>, bukan {ref!r}") from None
    row = conn.execute("""SELECT c.id FROM chapters c JOIN series s ON s.id = c.series_id
                          WHERE s.slug = %s AND c.number = %s""", (slug, number)).fetchone()
    if not row:
        raise LookupError(f"chapter tidak ditemukan: {ref}")
    return str(row["id"])


# gpu: "auto" = batch dikirim lewat Kaggle API; "semi" = pemilik menjalankan kode sementara di notebook sendiri.
# review: "on" = setelah gambar terambil, chapter berhenti di status needs_review sampai pemilik memeriksanya.
CHAPTER_OPTIONS = {"reasoning": (None, "default", "low", "medium", "high"),
                   "gpu": (None, "default", "auto", "semi"),
                   "review": (None, "default", "on")}


def wants_review(conn, chapter_id) -> bool:
    row = conn.execute("SELECT meta->'options'->>'review' AS r FROM chapters WHERE id = %s", (chapter_id,)).fetchone()
    return bool(row) and row["r"] == "on"


def set_option(conn, chapter_id, key: str, value) -> None:
    """Simpan opsi per chapter (dipakai tahap berikutnya), mis. reasoning=low. value None/"default" = hapus."""
    import json

    if key not in CHAPTER_OPTIONS or value not in CHAPTER_OPTIONS[key]:
        raise ValueError(f"opsi tidak dikenal: {key}={value!r}")
    if value in (None, "default"):
        conn.execute("UPDATE chapters SET meta = meta #- %s WHERE id = %s", (["options", key], chapter_id))
    else:
        conn.execute("""UPDATE chapters SET meta = jsonb_set(jsonb_set(meta, '{options}',
                          coalesce(meta->'options', '{}'::jsonb)), %s, %s::jsonb) WHERE id = %s""",
                     (["options", key], json.dumps(value), chapter_id))


def reset_translations(conn, chapter_id) -> int:
    """Kosongkan hasil GLM chapter (posisi region tetap) agar translate berikutnya memanggil GLM dari awal."""
    rows = conn.execute(
        """UPDATE regions SET category = NULL, source_text = NULL, translated_text = NULL,
                  translated_before_polish = NULL, polished = false, translate = NULL, model = NULL,
                  updated_at = now()
           WHERE page_id IN (SELECT id FROM pages WHERE chapter_id = %s) RETURNING id""", (chapter_id,)).fetchall()
    return len(rows)


def page_name(idx: int) -> str:
    """Nama halaman di det.json dan ID prompt: "001"."""
    return f"{idx:03d}"


def local_image(st: Storage, ctx: ChapterCtx, page: dict, kind: str) -> Path:
    """Path lokal gambar (raw/clean) halaman; diunduh dari storage bila belum ada di cache.

    Raw di cache yang ukurannya tidak sama dengan pages.bytes dianggap basi (mis. chapter di-collect ulang dengan
    nama berkas yang sama) dan diunduh ulang.
    """
    key = page[f"{kind}_key"]
    if not key:
        raise FileNotFoundError(f"{ctx.label} hal. {page['idx']}: {kind}_key kosong")
    p = ctx.work_dir / kind / Path(key).name
    stale = kind == "raw" and page.get("bytes") and p.exists() and p.stat().st_size != page["bytes"]
    if stale or not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".part")
        tmp.write_bytes(st.get_bytes(key))
        tmp.replace(p)
    return p


def prefetch(st: Storage, ctx: ChapterCtx, kinds=("raw", "clean"), workers: int = 8) -> None:
    from concurrent.futures import ThreadPoolExecutor

    items = [(p, k) for p in ctx.pages for k in kinds if p.get(f"{k}_key")]
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(lambda a: local_image(st, ctx, a[0], a[1]), items))


def load_det(st: Storage, ctx: ChapterCtx) -> dict:
    return json.loads(st.get_bytes(ctx.det_key))


def clear_work_dir(ctx: ChapterCtx) -> None:
    shutil.rmtree(ctx.work_dir, ignore_errors=True)
