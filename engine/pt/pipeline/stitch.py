"""Jahit ulang irisan halaman webtoon sebelum deteksi.

Beberapa situs memotong chapter menjadi irisan pendek (comix.to ch-18: 291 irisan 3375×1500 px). Balon teks yang
terbelah di batas irisan lalu dideteksi, dihapus, dan diterjemahkan sebagai dua balon terpisah -> kalimat terpotong,
teks dobel, huruf mengecil, sisa coretan. Di sini semua irisan disambung lalu dipotong ulang HANYA di celah polos
(baris berwarna seragam antar panel), dengan tinggi halaman relatif terhadap lebar (≈ bentuk halaman ch-16).

Dua tahap agar hemat memori: (1) tiap irisan dipindai dari versi kecilnya (tinggi = tinggi setelah lebarnya
disamakan) untuk mencatat baris polos; titik potong dipilih dari catatan itu. (2) irisan didekode penuh, lebarnya
disamakan (LANCZOS), dan ditempel ke halaman baru. Dekode/resize/encode berjalan paralel (Pillow melepas GIL),
dengan jendela terbatas agar memori tetap kecil.
"""

from __future__ import annotations

import io
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

MAX_WIDTH = 1600      # lebar halaman hasil (gambar lebih lebar diperkecil; detektor & GLM memperkecil juga)
TARGET_RATIO = 1.8    # tinggi halaman yang diincar = 1,8 × lebar
MIN_RATIO = 1.0       # jangan potong lebih pendek dari 1 × lebar
MAX_RATIO = 2.6       # cari celah sampai 2,6 × lebar
HARD_RATIO = 5.0      # tanpa celah sama sekali: potong paksa di 5 × lebar
GUTTER_RATIO = 0.03   # celah polos minimal = 3% lebar (≥ 40 px) — lebih tinggi dari jarak antar baris teks
UNIFORM_STD = 3.0     # simpangan baku terang dalam satu baris agar dianggap polos
SCAN_WIDTH = 800      # lebar versi kecil untuk memindai baris polos (sama dengan sampel kolom [:, ::2] dulu)
WEBP_QUALITY = 92
MAX_UPSCALE = 4               # irisan boleh diperbesar maks 4× agar lebarnya sama
MAX_SLICE_PIXELS = 150_000_000  # satu irisan setelah disamakan lebarnya (Pillow menolak > ±179 juta piksel)
WORKERS = max(2, min(8, os.cpu_count() or 4))


class Unstitchable(ValueError):
    """Irisan tidak aman/wajar untuk dijahit; halaman asli dipakai apa adanya."""


def _scaled_height(w: int, h: int, width: int) -> int:
    return h if w == width else max(1, round(h * width / w))


def _prepare(data: bytes, width: int) -> Image.Image:
    im = Image.open(io.BytesIO(data)).convert("RGB")
    if im.width != width:
        im = im.resize((width, _scaled_height(im.width, im.height, width)), Image.LANCZOS)
    return im


def _uniform(im: Image.Image) -> np.ndarray:
    """Penanda baris polos dari gambar berukuran akhir (cara lama, dipakai untuk pembanding)."""
    g = np.asarray(im.convert("L"), dtype=np.float32)[:, ::2]
    return g.std(axis=1) <= UNIFORM_STD


def _scan(data: bytes, width: int) -> np.ndarray:
    """Penanda baris polos satu irisan; jumlah baris = tinggi irisan setelah lebarnya disamakan."""
    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size
        th = _scaled_height(w, h, width)
        sw = min(width, SCAN_WIDTH)
        im.draft("L", (sw, th))  # JPEG: dekode langsung pada skala 1/2–1/8 (tetap ≥ ukuran yang diminta)
        g = im.convert("L")
        if g.size != (sw, th):
            g = g.resize((sw, th), Image.BILINEAR)
        return np.asarray(g, dtype=np.float32).std(axis=1) <= UNIFORM_STD


def plan_cuts(uniform: np.ndarray, width: int) -> list[int]:
    """Posisi potong (y) dari penanda baris polos seluruh chapter. Pure function (mudah dites)."""
    total = len(uniform)
    lo_r, hi_r, tgt = int(width * MIN_RATIO), int(width * MAX_RATIO), int(width * TARGET_RATIO)
    hard, min_gap = int(width * HARD_RATIO), max(40, int(width * GUTTER_RATIO))
    # celah polos: (awal, akhir)
    gaps, start = [], None
    for y, u in enumerate(np.append(uniform, False)):
        if u and start is None:
            start = y
        elif not u and start is not None:
            if y - start >= min_gap:
                gaps.append((start, y))
            start = None
    mids = [(a + b) // 2 for a, b in gaps]
    cuts, pos = [], 0
    while total - pos > hi_r:
        cands = [m for m in mids if pos + lo_r <= m <= pos + hi_r]
        if not cands:
            cands = [m for m in mids if pos + lo_r <= m <= pos + hard]
        cut = min(cands, key=lambda m: abs(m - (pos + tgt))) if cands else pos + hard
        cut = min(cut, total)
        cuts.append(cut)
        pos = cut
    if cuts and total - cuts[-1] < lo_r // 3:
        cuts.pop()  # sisa sangat pendek: ikut halaman terakhir
    return cuts


def _webp(page: Image.Image) -> bytes:
    buf = io.BytesIO()
    page.save(buf, "WEBP", quality=WEBP_QUALITY, method=4)
    return buf.getvalue()


def _prepared(ex: ThreadPoolExecutor, images: list[bytes], width: int):
    """Irisan berukuran akhir, berurutan; didekode paralel dengan jendela 2×WORKERS (memori terbatas)."""
    window = WORKERS * 2
    for start in range(0, len(images), window):
        yield from ex.map(lambda d: _prepare(d, width), images[start:start + window])


def stitch(images: list[bytes]) -> list[bytes]:
    """Irisan (bytes gambar, urut baca) -> halaman baru (WEBP) yang dipotong di celah polos."""
    if not images:
        return []
    sizes = []
    for data in images:
        with Image.open(io.BytesIO(data)) as im:
            sizes.append(im.size)
    width = min(MAX_WIDTH, Counter(w for w, _ in sizes).most_common(1)[0][0])
    # pengaman memori: gambar sempit yang diperbesar berlipat (mis. 8 px -> 1600 px) membengkak -> jangan dijahit.
    # Gambar yang memang sangat panjang (satu strip utuh, mis. 1200×86.400) justru wajib dipotong di sini.
    if any(width / max(w, 1) > MAX_UPSCALE or h * (width / max(w, 1)) * width > MAX_SLICE_PIXELS
           for w, h in sizes):
        raise Unstitchable("ukuran irisan tidak wajar")
    heights = [_scaled_height(w, h, width) for w, h in sizes]

    with ThreadPoolExecutor(WORKERS) as ex:
        # tahap 1: baris polos seluruh chapter -> titik potong
        flags = list(ex.map(lambda d: _scan(d, width), images))
        uniform = np.concatenate(flags)
        bounds = plan_cuts(uniform, width) + [len(uniform)]

        # tahap 2: susun halaman baru (setiap irisan bisa mengisi akhir satu halaman dan awal halaman berikut)
        ranges = list(zip([0] + bounds[:-1], bounds))
        encoded = []
        pi = 0
        page = Image.new("RGB", (width, ranges[0][1] - ranges[0][0]), "white")
        y = 0
        for im, h in zip(_prepared(ex, images, width), heights):
            seg_end = y + h
            while pi < len(ranges):
                ps, pe = ranges[pi]
                a, b = max(y, ps), min(seg_end, pe)
                if b > a:
                    page.paste(im.crop((0, a - y, width, b - y)), (0, a - ps))
                if seg_end < pe:
                    break  # halaman belum penuh: lanjut irisan berikutnya
                encoded.append(ex.submit(_webp, page))
                pi += 1
                if pi < len(ranges):
                    page = Image.new("RGB", (width, ranges[pi][1] - ranges[pi][0]), "white")
                if seg_end == pe:
                    break
            y = seg_end
        return [f.result() for f in encoded]


def enabled() -> bool:
    """config/engine.json "stitch" (bawaan: true)."""
    from .. import config

    return config.engine_options().get("stitch", True) is not False


def apply(pages: list[tuple[int, bytes, str]]) -> list[tuple[int, bytes, str]]:
    """[(idx, data, ext)] -> halaman hasil jahit ulang (idx baru 1..n, .webp). Satu halaman: dibiarkan."""
    if len(pages) <= 1 or not enabled():
        return pages
    try:
        out = stitch([d for _, d, _ in pages])
    except Unstitchable:
        return pages
    return [(i, data, ".webp") for i, data in enumerate(out, start=1)]
