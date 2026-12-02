"""Tempel terjemahan ke halaman: piksel bersih LaMa di area yang diterjemahkan, lalu tata teks di dalam balon.

Disalin dari collector/glm_stage.py tanpa perubahan perilaku (D6). Tes `test_render_identical` membandingkan
hasilnya per piksel dengan kode lama.
"""

from __future__ import annotations

import io
import urllib.request
from functools import lru_cache
from pathlib import Path

from .. import config
from .regions import _contains

FONTS = {
    "dialog": ("ComicNeue-Bold.ttf", "https://github.com/google/fonts/raw/main/ofl/comicneue/ComicNeue-Bold.ttf"),
    "sfx": ("Bangers-Regular.ttf", "https://github.com/google/fonts/raw/main/ofl/bangers/Bangers-Regular.ttf"),
}


def font_dir() -> Path:
    return Path(config.env("PT_FONT_DIR") or config.ROOT / "collector" / "fonts")


def _font_path(kind: str) -> Path | None:
    name, url = FONTS[kind]
    p = font_dir() / name
    if not p.exists():
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(url, p)
        except Exception:  # noqa: BLE001
            return None
    return p


@lru_cache(maxsize=256)
def _font(kind: str, size: int, custom: str | None):
    from PIL import ImageFont

    if custom:  # path .ttf/.otf milik user, mis. "collector/fonts/animeace2_reg.ttf"
        cp = Path(custom) if Path(custom).is_absolute() else config.ROOT / custom
        try:
            return ImageFont.truetype(str(cp), size)
        except OSError:
            pass
    p = _font_path(kind)
    for cand in ([str(p)] if p else []) + ["arialbd.ttf", "DejaVuSans-Bold.ttf"]:
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default()


def font(kind: str, size: int):
    return _font(kind, size, config.engine_options().get("font_" + kind))


def _wrap(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if draw.textlength(t, font=fnt) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def _layout_rect(r: dict, W: int) -> tuple[int, int, int, int]:
    tx0, ty0, tx1, ty1 = r["box"]
    if r.get("bubble") and r.get("shared"):
        # beberapa teks dalam satu balon (balon menempel): pakai area teks masing-masing, sedikit diperlebar
        bx0, by0, bx1, by1 = r["bubble"]
        gx, gy = int((tx1 - tx0) * 0.15), int((ty1 - ty0) * 0.15)
        return max(bx0, tx0 - gx), max(by0, ty0 - gy), min(bx1, tx1 + gx), min(by1, ty1 + gy)
    if r.get("bubble"):
        bx0, by0, bx1, by1 = r["bubble"]
        bw, bh = bx1 - bx0, by1 - by0
        x0, y0, x1, y1 = bx0 + bw * 0.13, by0 + bh * 0.17, bx1 - bw * 0.13, by1 - bh * 0.17
        return int(min(x0, tx0)), int(min(y0, ty0)), int(max(x1, tx1)), int(max(y1, ty1))
    grow = int(min((tx1 - tx0) * 0.25, 80))
    return max(0, tx0 - grow // 2), ty0, min(W, tx1 + grow // 2), ty1 + int((ty1 - ty0) * 0.15)


def _shrink_away(rect, obstacle, keep_box):
    """Kecilkan rect supaya tidak menimpa obstacle, tanpa membuang area teks aslinya sendiri (keep_box)."""
    x0, y0, x1, y1 = rect
    ox0, oy0, ox1, oy1 = obstacle
    if ox1 <= x0 or ox0 >= x1 or oy1 <= y0 or oy0 >= y1:
        return rect
    cands = []
    if ox0 >= keep_box[2]:
        cands.append(((x1 - ox0) * (y1 - y0), (x0, y0, ox0 - 4, y1)))
    if ox1 <= keep_box[0]:
        cands.append(((ox1 - x0) * (y1 - y0), (ox1 + 4, y0, x1, y1)))
    if oy0 >= keep_box[3]:
        cands.append(((y1 - oy0) * (x1 - x0), (x0, y0, x1, oy0 - 4)))
    if oy1 <= keep_box[1]:
        cands.append(((oy1 - y0) * (x1 - x0), (x0, oy1 + 4, x1, y1)))
    return min(cands)[1] if cands else rect


def layout_rects(regions: list[dict], W: int) -> dict:
    rects = {r["id"]: _layout_rect(r, W) for r in regions}
    for r in regions:
        rect = rects[r["id"]]
        for o in regions:
            if o is r:
                continue
            rect = _shrink_away(rect, o["box"], r["box"])
            ob = o.get("bubble")
            if ob and ob != r.get("bubble") and not _contains(ob, r["box"], 0.3):
                rect = _shrink_away(rect, ob, r["box"])
        rects[r["id"]] = rect
    return rects


def render_page(raw, clean, regions: list[dict], results: dict, translate_cats: set[str]):
    from PIL import ImageDraw, ImageStat

    out = raw.convert("RGB").copy()
    draw = ImageDraw.Draw(out)
    done = []
    for r in regions:
        res = results.get(r["id"]) or {}
        cat, tr = res.get("cat", "other"), (res.get("tr") or "").strip()
        if cat not in translate_cats or not tr:
            continue
        x0, y0, x1, y1 = r["box"]
        p = 5
        box = (max(0, x0 - p), max(0, y0 - p), min(out.width, x1 + p), min(out.height, y1 + p))
        out.paste(clean.crop(box), box[:2])
        done.append((r, cat, tr.upper()))
    rects = layout_rects(regions, out.width)
    for r, cat, text in done:
        rx0, ry0, rx1, ry1 = rects[r["id"]]
        max_w, max_h = max(30, rx1 - rx0), max(20, ry1 - ry0)
        kind = "sfx" if cat.startswith("sfx") else "dialog"
        bgc = ImageStat.Stat(clean.crop((rx0, ry0, rx1, ry1)).convert("L")).median[0]
        color = (20, 20, 20) if bgc > 110 else (245, 245, 245)
        size = int(min(56, max_h * 0.45, (r["box"][3] - r["box"][1]) * 0.6 + 14))
        while True:
            fnt = font(kind, size)
            lines = _wrap(draw, text, fnt, max_w)
            lh = int(size * 1.12)
            if (lh * len(lines) <= max_h and all(draw.textlength(l, font=fnt) <= max_w for l in lines)) or size <= 16:
                break
            size -= 1
        y = int((ry0 + ry1) / 2 - lh * len(lines) / 2)
        stroke = 2 if r.get("bubble") is None else 0  # teks di luar balon diberi garis tepi agar terbaca
        for l in lines:
            tw = draw.textlength(l, font=fnt)
            draw.text((int((rx0 + rx1) / 2 - tw / 2), y), l, font=fnt, fill=color,
                      stroke_width=stroke, stroke_fill=(255, 255, 255) if color[0] < 128 else (0, 0, 0))
            y += lh
    return out


def encode_webp(img, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=quality)
    return buf.getvalue()
