"""Cache lokal gambar chapter (WORK_DIR) tidak boleh basi setelah raw/clean diganti di storage."""

from __future__ import annotations

import io
from contextlib import contextmanager

import pytest
from PIL import Image

from pt.pipeline import collect_stage, context
from tests.fakes import FakeStorage


def _webp(w: int, h: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "WEBP")
    return buf.getvalue()


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setattr(context.ChapterCtx, "work_dir", property(lambda self: tmp_path / self.id))
    return context.ChapterCtx(id="ch1", owner_id="u1", series_id="s1", series_slug="seri", series_title="Seri",
                              number=16, source_url=None, glossary={})


def test_local_image_redownloads_stale_raw(ctx):
    st = FakeStorage()
    key = ctx.key("raw", 1)
    old, new = _webp(1200, 300), _webp(1600, 400)
    st.put_bytes(key, old)
    page = {"idx": 1, "raw_key": key, "bytes": len(old)}
    assert context.local_image(st, ctx, page, "raw").read_bytes() == old

    # chapter di-collect ulang: nama berkas sama, isi beda
    st.put_bytes(key, new)
    p = context.local_image(st, ctx, {**page, "bytes": len(new)}, "raw")
    assert p.read_bytes() == new
    with Image.open(p) as im:
        assert im.size == (1600, 400)


def test_local_image_keeps_valid_cache(ctx):
    st = FakeStorage()
    key = ctx.key("raw", 1)
    data = _webp(100, 100)
    st.put_bytes(key, data)
    page = {"idx": 1, "raw_key": key, "bytes": len(data)}
    context.local_image(st, ctx, page, "raw")
    st.objects.clear()  # cache valid -> tidak menyentuh storage lagi
    assert context.local_image(st, ctx, page, "raw").read_bytes() == data


class _Conn:
    """Koneksi tiruan minimal untuk save_pages."""

    def __init__(self):
        self.sql: list[str] = []

    @contextmanager
    def transaction(self):
        yield

    def execute(self, sql, params=None):
        self.sql.append(sql)

    @contextmanager
    def cursor(self):
        conn = self

        class _Cur:
            def executemany(self, sql, rows):
                conn.sql.append(sql)

        yield _Cur()


def test_save_pages_clears_chapter_cache(ctx):
    stale = ctx.work_dir / "clean" / "001.webp"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"lama")
    n = collect_stage.save_pages(_Conn(), FakeStorage(), ctx, [(1, _webp(10, 10), ".webp")])
    assert n == 1
    assert not ctx.work_dir.exists()
