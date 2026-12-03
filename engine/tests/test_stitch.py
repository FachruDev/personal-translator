"""Jahit ulang irisan webtoon: potong hanya di celah polos, balon yang terbelah disatukan kembali."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw

from pt.pipeline import stitch


def _png(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _strip(width: int, height: int, gutters: list[int], gutter_h: int = 80) -> Image.Image:
    """Gambar panjang bertekstur (tidak polos) dengan celah putih polos di posisi `gutters`."""
    rng = np.random.default_rng(0)
    arr = rng.integers(0, 255, (height, width, 3), dtype=np.uint8)
    for g in gutters:
        arr[g:g + gutter_h] = 255
    return Image.fromarray(arr)


def test_plan_cuts_prefers_gutters_near_target():
    width = 100
    uniform = np.zeros(1000, dtype=bool)
    uniform[150:200] = True   # celah, tengah 175 (= 1,75 × lebar)
    uniform[600:650] = True   # celah, tengah 625
    cuts = stitch.plan_cuts(uniform, width)
    assert cuts == [175, 625]


def test_plan_cuts_ignores_short_uniform_runs_and_forces_without_gutters():
    width = 100
    uniform = np.zeros(1200, dtype=bool)
    uniform[150:170] = True   # 20 px < 40 px minimum: jarak antar baris teks, bukan celah
    assert stitch.plan_cuts(uniform, width) == [500, 1000]  # paksa di 5 × lebar


def test_plan_cuts_short_chapter_and_tiny_tail():
    width = 100
    assert stitch.plan_cuts(np.ones(200, dtype=bool), width) == []      # muat satu halaman
    uniform = np.zeros(290, dtype=bool)
    uniform[260:290] = True
    assert stitch.plan_cuts(uniform, width) == []                       # sisa sangat pendek ikut halaman terakhir


def test_stitch_rejoins_split_balloon_and_cuts_at_gutters():
    width = 200
    full = _strip(width, 2000, gutters=[340, 1100, 1600])
    draw = ImageDraw.Draw(full)
    draw.ellipse((20, 560, 180, 700), fill="white", outline="black")  # "balon" melintasi batas irisan 600
    slices = [_png(full.crop((0, y, width, min(y + 300, 2000)))) for y in range(0, 2000, 300)]

    pages = stitch.stitch(slices)
    ims = [Image.open(io.BytesIO(p)).convert("RGB") for p in pages]
    assert all(im.width == width for im in ims)
    assert sum(im.height for im in ims) == 2000
    bounds = np.cumsum([im.height for im in ims])[:-1]
    # setiap potongan jatuh di dalam celah polos, balon (560..700) utuh dalam satu halaman
    assert len(bounds) == 3 and all(any(g <= b < g + 80 for g in (340, 1100, 1600)) for b in bounds)
    assert not any(560 <= b <= 700 for b in bounds)


def test_stitch_normalizes_width():
    big = _strip(3200, 900, gutters=[])
    out = stitch.stitch([_png(big.crop((0, 0, 3200, 450))), _png(big.crop((0, 450, 3200, 900)))])
    assert len(out) == 1
    assert Image.open(io.BytesIO(out[0])).size == (stitch.MAX_WIDTH, 450)


def test_apply_keeps_pages_when_a_slice_would_blow_up():
    normal = _png(Image.new("RGB", (800, 1200), "white"))
    needle = _png(Image.new("RGB", (8, 1200), "white"))  # lebar 8 -> 800: tinggi 120.000 px
    pages = [(1, normal, ".png"), (2, normal, ".png"), (3, needle, ".png")]
    assert stitch.apply(pages) == pages


def test_apply_respects_option(monkeypatch):
    pages = [(1, b"a", ".jpg"), (2, b"b", ".jpg")]
    monkeypatch.setattr(stitch, "enabled", lambda: False)
    assert stitch.apply(pages) == pages
    assert stitch.apply(pages[:1]) == pages[:1]
