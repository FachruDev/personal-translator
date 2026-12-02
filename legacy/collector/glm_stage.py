"""Tahap 2 (PC): GLM membaca, menggolongkan, dan menerjemahkan teks; lalu hasil akhir disusun.

Input per chapter (dari tahap 1 / Kaggle):
  raw/NNN.webp      halaman asli
  clean/NNN.webp    halaman tanpa teks (LaMa)
  det.json          kotak teks & balon per halaman

Langkah:
  1. Kumpulkan area teks (text_bubble/text_free) per halaman, urut baca, pasangkan dengan balonnya.
  2. Kirim potongan gambar beberapa halaman sekaligus ke GLM (OpenRouter), minta JSON:
     {"id": "<hal>-<n>", "cat": kategori, "en": teks asli, "tr": terjemahan}.
     Hasil disimpan di glm_cache.json (tidak memakai kuota lagi saat diulang).
  3. Kategori yang diterjemahkan (default: dialog, pikiran, narasi, judul, papan/layar, catatan)
     -> tempel piksel 'clean' di area itu lalu tulis terjemahannya. Kategori lain dibiarkan asli.
  4. Simpan id/NNN.webp, translations.json, PDF.

Kunci API dibaca dari .env (OPENROUTER_API atau OPENROUTER_API_KEY) dan tidak pernah dicetak.
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "collector" / "fonts"
FONTS = {
    "dialog": ("ComicNeue-Bold.ttf", "https://github.com/google/fonts/raw/main/ofl/comicneue/ComicNeue-Bold.ttf"),
    "sfx": ("Bangers-Regular.ttf", "https://github.com/google/fonts/raw/main/ofl/bangers/Bangers-Regular.ttf"),
}
PROVIDERS = {
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", ("OPENROUTER_API_KEY", "OPENROUTER_API")),
    "zai": ("https://api.z.ai/api/paas/v4/chat/completions", ("ZAI_API_KEY", "ZAI_API")),
    # Neon AI Gateway: URL dari NEON_AI_GATEWAY_BASE_URL (per branch) + /v1/chat/completions
    "neon": ("{NEON_AI_GATEWAY_BASE_URL}/v1/chat/completions", ("NEON_AI_GATEWAY_TOKEN",)),
}
# harga per 1 juta token (input, output) untuk perkiraan biaya; None = tidak diketahui
PRICES = {"glm-5-3-flash": (0.15, 0.50), "z-ai/glm-5.3-flash": (0.0525, 0.42), "glm-4.6v-flash": (0.0, 0.0)}


def _url(provider: str) -> str:
    _load_env()
    url = PROVIDERS[provider][0]
    if "{NEON_AI_GATEWAY_BASE_URL}" in url:
        base = os.environ.get("NEON_AI_GATEWAY_BASE_URL", "").rstrip("/")
        if not base:
            raise RuntimeError("NEON_AI_GATEWAY_BASE_URL tidak ada di .env.")
        url = url.replace("{NEON_AI_GATEWAY_BASE_URL}", base)
    return url


def settings() -> dict:
    """Pengaturan model: collector/config.json, mis. {"provider": "zai", "glm_model": "glm-4.6v-flash"}."""
    cfg = {"provider": "openrouter", "glm_model": "z-ai/glm-5.3-flash"}
    f = ROOT / "collector" / "config.json"
    if f.exists():
        try:
            cfg.update(json.loads(f.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            pass
    if os.environ.get("PT_GLM_MODEL"):
        cfg["glm_model"] = os.environ["PT_GLM_MODEL"]
    return cfg


MODEL = settings()["glm_model"]

CATEGORIES = {
    "speech": "dialog di balon",
    "thought": "pikiran/monolog batin",
    "narration": "kotak narasi",
    "title": "judul chapter/cerita",
    "sign": "tulisan di papan, layar HP, kertas, dsb.",
    "sidenote": "catatan kecil di samping (bukan dari penerjemah scan)",
    "sfx_small": "efek suara kecil",
    "sfx_large": "efek suara besar/dekoratif",
    "credit": "kredit/catatan grup scanlation, watermark, logo, URL",
    "other": "lainnya / bukan teks",
}
DEFAULT_TRANSLATE = ["speech", "thought", "narration", "title", "sign", "sidenote"]

SYSTEM = (
    "Kamu penerjemah komik/webtoon profesional dari bahasa Inggris ke bahasa Indonesia, setara scanlator berpengalaman. "
    "Kamu menerima potongan gambar area teks dari beberapa halaman berurutan dalam satu chapter. Setiap potongan "
    "punya ID '<halaman>-<nomor>' dan urut sesuai urutan baca. Untuk SETIAP potongan:\n"
    "1. Baca teksnya persis dari gambar (perbaiki pemisahan baris; abaikan huruf yang terpotong di tepi).\n"
    "2. Tentukan kategorinya, salah satu dari: " + ", ".join(f"{k} ({v})" for k, v in CATEGORIES.items()) + ".\n"
    "3. Terjemahkan ke bahasa Indonesia yang natural seperti percakapan asli orang Indonesia, bukan terjemahan "
    "kata per kata. Ungkapan diterjemahkan maknanya (contoh: \"What's up?!\" -> \"Ada apa?!\", \"That hurt!\" -> "
    "\"Sakit tahu!\", \"Do you happen to like me?\" -> \"Jangan-jangan kamu suka aku, ya?\"). "
    "Jaga kesinambungan percakapan antar balon dan antar halaman. Singkat agar muat di balon. "
    "Pertahankan nama orang, '...', '~', '!', '?'. Jangan menambah informasi.\n"
    "Balas HANYA JSON array: [{\"id\": \"...\", \"cat\": \"...\", \"en\": \"...\", \"tr\": \"...\"}, ...] "
    "satu objek per potongan, tanpa teks lain."
)


# --------------------------------------------------------------------------- util

def _load_env() -> None:
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            k, v = k.strip().removeprefix("export ").strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


def _api_key(provider: str) -> str:
    _load_env()
    names = PROVIDERS[provider][1]
    key = next((os.environ[n] for n in names if os.environ.get(n)), "")
    if not key:
        raise RuntimeError(f"API key {provider} tidak ditemukan di .env ({' atau '.join(names)}).")
    return key


def _font_path(kind: str) -> Path | None:
    name, url = FONTS[kind]
    p = FONT_DIR / name
    if not p.exists():
        try:
            FONT_DIR.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(url, p)
        except Exception:  # noqa: BLE001
            return None
    return p


def _font(kind: str, size: int):
    from PIL import ImageFont

    custom = settings().get("font_" + kind)  # path .ttf/.otf milik user, mis. "collector/fonts/animeace2_reg.ttf"
    if custom:
        cp = Path(custom) if Path(custom).is_absolute() else ROOT / custom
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


class QuotaExhausted(RuntimeError):
    pass


# --------------------------------------------------------------------------- regions

def _contains(outer, inner, frac=0.6) -> bool:
    ix0, iy0 = max(outer[0], inner[0]), max(outer[1], inner[1])
    ix1, iy1 = min(outer[2], inner[2]), min(outer[3], inner[3])
    inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
    area = max(1, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return inter / area >= frac


def page_regions(page: str, info: dict, min_score: float = 0.4) -> list[dict]:
    dets = [d for d in info["dets"] if d["score"] >= min_score]
    bubbles = [d["box"] for d in dets if d["label"] == "bubble"]
    texts = [d for d in dets if d["label"] in ("text_bubble", "text_free")]
    texts.sort(key=lambda d: (d["box"][1], d["box"][0]))
    out = []
    for n, d in enumerate(texts, 1):
        bub = None
        cands = [b for b in bubbles if _contains(b, d["box"])]
        if cands:
            bub = min(cands, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        out.append({"id": f"{page}-{n}", "page": page, "box": d["box"], "label": d["label"], "bubble": bub})
    per_bubble: dict = {}
    for r in out:
        if r["bubble"]:
            per_bubble.setdefault(tuple(r["bubble"]), []).append(r)
    for rs in per_bubble.values():
        for r in rs:
            r["shared"] = len(rs) > 1
    return out


def _crop_b64(img, box, pad: int = 10, max_side: int = 768) -> str:
    x0, y0, x1, y1 = box
    c = img.crop((max(0, x0 - pad), max(0, y0 - pad), min(img.width, x1 + pad), min(img.height, y1 + pad)))
    s = max(c.size)
    if s > max_side:
        c = c.resize((int(c.width * max_side / s), int(c.height * max_side / s)))
    buf = io.BytesIO()
    c.convert("RGB").save(buf, "JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode()


# --------------------------------------------------------------------------- GLM

def _style(glossary: dict) -> str:
    parts = []
    if glossary.get("style"):
        parts.append("Gaya bahasa: " + glossary["style"])
    if glossary.get("names"):
        parts.append("Nama tokoh (tulis persis): " + ", ".join(glossary["names"]))
    if glossary.get("terms"):
        parts.append("Istilah tetap: " + "; ".join(f"{k} = {v}" for k, v in glossary["terms"].items()))
    if glossary.get("notes"):
        parts.append("Sinopsis/konteks: " + glossary["notes"])
    return "\n".join(parts)


USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "requests": 0}


def call_glm(regions: list[dict], images: dict, glossary: dict, context: list[str], log=print,
             provider: str | None = None, model: str | None = None) -> list[dict]:
    import requests

    content = []
    for r in regions:
        content.append({"type": "text", "text": f"ID {r['id']}:"})
        content.append({"type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + _crop_b64(images[r["page"]], r["box"])}})
    tail = _style(glossary)
    if context:
        tail += "\nKonteks terjemahan sebelumnya (jangan diterjemahkan ulang): " + json.dumps(context[-10:], ensure_ascii=False)
    tail += f"\nBalas JSON array untuk {len(regions)} potongan di atas (ID: {regions[0]['id']} s.d. {regions[-1]['id']})."
    content.append({"type": "text", "text": tail})
    cfg = settings()
    provider = provider or cfg["provider"]
    body = {
        "model": model or cfg["glm_model"],
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
        "temperature": 0.2,
        "max_tokens": 2000 + 250 * len(regions),  # model "reasoning" ikut memakai jatah token
    }
    if provider == "openrouter":
        body["reasoning"] = {"exclude": True}
    elif provider == "zai":
        body["thinking"] = {"type": "disabled"}
    headers = {"Authorization": f"Bearer {_api_key(provider)}", "Content-Type": "application/json",
               "X-Title": "personal-translator"}
    last = ""
    for attempt in range(5):
        resp = requests.post(_url(provider), headers=headers, json=body, timeout=300)
        if resp.status_code == 429:
            msg = resp.text[:300]
            if "per day" in msg.lower() or "free-models-per-day" in msg.lower():
                raise QuotaExhausted("Kuota harian OpenRouter gratis habis (50 permintaan/hari). Lanjut besok.")
            wait = 20 * (attempt + 1)
            log(f"    batas per menit, tunggu {wait} dtk")
            time.sleep(wait)
            continue
        if resp.status_code >= 400:
            last = f"HTTP {resp.status_code}: {resp.text[:300]}"
            if resp.status_code in (400, 401, 402, 403, 404):
                raise RuntimeError(last)
            time.sleep(5 * (attempt + 1))
            continue
        data = resp.json()
        if data.get("error"):
            last = str(data["error"])[:300]
            time.sleep(5 * (attempt + 1))
            continue
        u = data.get("usage") or {}
        USAGE["prompt_tokens"] += int(u.get("prompt_tokens") or 0)
        USAGE["completion_tokens"] += int(u.get("completion_tokens") or 0)
        USAGE["requests"] += 1
        content_ = data["choices"][0]["message"].get("content") or ""
        if isinstance(content_, list):  # beberapa model mengembalikan array bagian teks
            content_ = "".join(c.get("text", "") for c in content_ if isinstance(c, dict))
        text = content_.strip()
        m = re.search(r"\[.*\]", text, re.S)
        try:
            arr = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            arr = None
        if isinstance(arr, list):
            got = {str(o.get("id")): o for o in arr if isinstance(o, dict)}
            missing = [r["id"] for r in regions if r["id"] not in got]
            if len(missing) <= max(0, len(regions) // 10):
                return [got.get(r["id"], {"id": r["id"], "cat": "other", "en": "", "tr": ""}) for r in regions]
            last = f"jawaban kurang {len(missing)} ID: {missing[:5]}"
        else:
            last = f"bukan JSON: {text[:200]}"
        log(f"    ulang ({last[:120]})")
        time.sleep(3)
    raise RuntimeError(f"GLM gagal: {last}")


POLISH_SYSTEM = (
    "Kamu editor terjemahan komik bahasa Indonesia. Kamu menerima seluruh balon satu chapter (urut baca) berisi "
    "teks asli bahasa Inggris (en), kategori (cat), dan terjemahan (tr). Periksa dan perbaiki HANYA bila perlu: "
    "salah ketik/ejaan, kata ganti atau sapaan yang tidak konsisten antar tokoh, nama tokoh yang tidak konsisten, "
    "terjemahan yang salah makna atau terlalu kaku, kalimat yang tidak nyambung dengan balon sebelum/sesudahnya, "
    "dan kategori yang jelas keliru. Jangan mengubah gaya yang sudah natural. Pakai kata baku atau kata gaul yang "
    "umum dipakai orang Indonesia (mis. 'nabrak', bukan bentuk yang jarang/salah eja). Terjemahan tetap singkat agar muat di balon. "
    "Balas HANYA JSON array berisi objek yang diubah saja: [{\"id\": \"...\", \"tr\": \"...\", \"cat\": \"...\"}]; "
    "kosong [] bila tidak ada yang perlu diubah."
)


def polish(items: list[dict], glossary: dict, log=print, provider=None, model=None) -> dict:
    """Koreksi akhir satu chapter (teks saja). items: [{id, cat, en, tr}]. Hasil: {id: {tr, cat}} yang berubah."""
    import requests

    cfg = settings()
    provider = provider or cfg["provider"]
    changes: dict = {}
    for start in range(0, len(items), 120):
        chunk = items[start:start + 120]
        user = (_style(glossary) + "\nBalon:\n" + json.dumps(chunk, ensure_ascii=False))
        body = {"model": model or cfg["glm_model"], "temperature": 0.1, "max_tokens": 6000 + 60 * len(chunk),
                "messages": [{"role": "system", "content": POLISH_SYSTEM}, {"role": "user", "content": user}]}
        if provider == "openrouter":
            body["reasoning"] = {"exclude": True}
        headers = {"Authorization": f"Bearer {_api_key(provider)}", "Content-Type": "application/json"}
        for attempt in range(3):
            resp = requests.post(_url(provider), headers=headers, json=body, timeout=300)
            if resp.status_code >= 400:
                log(f"    koreksi: HTTP {resp.status_code} {resp.text[:150]}")
                time.sleep(5 * (attempt + 1))
                continue
            data = resp.json()
            u = data.get("usage") or {}
            USAGE["prompt_tokens"] += int(u.get("prompt_tokens") or 0)
            USAGE["completion_tokens"] += int(u.get("completion_tokens") or 0)
            USAGE["requests"] += 1
            text = data["choices"][0]["message"].get("content") or ""
            if isinstance(text, list):
                text = "".join(c.get("text", "") for c in text if isinstance(c, dict))
            m = re.search(r"\[.*\]", text, re.S)
            try:
                arr = json.loads(m.group(0)) if m else None
            except json.JSONDecodeError:
                arr = None
            if isinstance(arr, list):
                ids = {it["id"] for it in chunk}
                for o in arr:
                    if isinstance(o, dict) and o.get("id") in ids and (o.get("tr") or o.get("cat")):
                        changes[o["id"]] = {k: str(o[k]) for k in ("tr", "cat") if o.get(k)}
                break
            log(f"    koreksi: jawaban tidak terbaca, ulang ({text[:80]})")
            time.sleep(3)
    return changes


# --------------------------------------------------------------------------- render

def _wrap(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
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
            font = _font(kind, size)
            lines = _wrap(draw, text, font, max_w)
            lh = int(size * 1.12)
            if (lh * len(lines) <= max_h and all(draw.textlength(l, font=font) <= max_w for l in lines)) or size <= 16:
                break
            size -= 1
        y = int((ry0 + ry1) / 2 - lh * len(lines) / 2)
        stroke = 2 if r.get("bubble") is None else 0  # teks di luar balon diberi garis tepi agar terbaca
        for l in lines:
            tw = draw.textlength(l, font=font)
            draw.text((int((rx0 + rx1) / 2 - tw / 2), y), l, font=font, fill=color,
                      stroke_width=stroke, stroke_fill=(255, 255, 255) if color[0] < 128 else (0, 0, 0))
            y += lh
    return out


# --------------------------------------------------------------------------- chapter

def process_chapter(ch_dir: Path, translate_cats: list[str] | None = None, log=print,
                    max_regions_per_call: int = 20, max_pages_per_call: int = 8,
                    pages_only: list[str] | None = None, out_name: str = "id", cache_name: str = "glm_cache.json",
                    provider: str | None = None, model: str | None = None, write_translations: bool = True) -> dict:
    from PIL import Image

    det = json.loads((ch_dir / "det.json").read_text(encoding="utf-8"))
    gfile = ch_dir.parent / "glossary.json"
    glossary = json.loads(gfile.read_text(encoding="utf-8")) if gfile.exists() else {}
    cats = set(translate_cats or glossary.get("translate") or DEFAULT_TRANSLATE)
    cache_f = ch_dir / cache_name
    cache_f.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(cache_f.read_text(encoding="utf-8")) if cache_f.exists() else {}

    pages = sorted(det)
    if pages_only:
        pages = [p for p in pages if p in set(pages_only)]
    regions = {p: page_regions(p, det[p]) for p in pages}
    for k in USAGE:
        USAGE[k] = 0
    todo = [r for p in pages for r in regions[p] if r["id"] not in cache]

    # kelompokkan per beberapa halaman (hemat kuota, konteks nyambung)
    batches, cur, cur_pages = [], [], set()
    for r in todo:
        if cur and (len(cur) >= max_regions_per_call or (r["page"] not in cur_pages and len(cur_pages) >= max_pages_per_call)):
            batches.append(cur)
            cur, cur_pages = [], set()
        cur.append(r)
        cur_pages.add(r["page"])
    if cur:
        batches.append(cur)
    log(f"GLM: {len(todo)} area teks baru dalam {len(batches)} permintaan (cache: {len(cache)})")

    images = {}
    context = [v.get("tr", "") for v in list(cache.values())[-10:]]
    for i, b in enumerate(batches, 1):
        for p in {r["page"] for r in b}:
            if p not in images:
                images[p] = Image.open(next((ch_dir / "raw").glob(p + ".*"))).convert("RGB")
        t0 = time.time()
        res = call_glm(b, images, glossary, context, log=log, provider=provider, model=model)
        for r, o in zip(b, res):
            cache[r["id"]] = {"cat": str(o.get("cat", "other")), "en": str(o.get("en", "")), "tr": str(o.get("tr", ""))}
        context = (context + [o.get("tr", "") for o in res])[-12:]
        cache_f.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"  permintaan {i}/{len(batches)}: {len(b)} area, {time.time() - t0:.0f} dtk")
        if i < len(batches):
            time.sleep(3.5)  # batas 20 permintaan/menit

    cfg = settings()
    if cfg.get("polish", True) and any(not v.get("polished") for k, v in cache.items()
                                       if k.split("-")[0] in set(pages)):
        items = [{"id": r["id"], "cat": cache[r["id"]]["cat"], "en": cache[r["id"]]["en"], "tr": cache[r["id"]]["tr"]}
                 for p in pages for r in regions[p] if r["id"] in cache and cache[r["id"]].get("en")]
        t0 = time.time()
        try:
            changes = polish(items, glossary, log=log, provider=provider, model=model)
            for k, ch in changes.items():
                old = cache[k].get("tr")
                cache[k].update(ch)
                if ch.get("tr") and ch["tr"] != old:
                    cache[k]["tr_before_polish"] = old
            for p in pages:
                for r in regions[p]:
                    if r["id"] in cache:
                        cache[r["id"]]["polished"] = True
            cache_f.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
            log(f"  koreksi: {len(changes)} balon diperbaiki dari {len(items)} ({time.time() - t0:.0f} dtk)")
        except Exception as e:  # noqa: BLE001
            log(f"  koreksi dilewati: {type(e).__name__}: {str(e)[:150]}")

    out_dir = ch_dir / out_name
    out_dir.mkdir(parents=True, exist_ok=True)
    translations = {}
    counts: dict[str, int] = {}
    for p in pages:
        raw = Image.open(next((ch_dir / "raw").glob(p + ".*")))
        clean_p = ch_dir / "clean" / f"{p}.webp"
        clean = Image.open(clean_p).convert("RGB") if clean_p.exists() else raw.convert("RGB")
        render_page(raw, clean, regions[p], cache, cats).save(out_dir / f"{p}.webp", "WEBP", quality=88)
        translations[p] = []
        for r in regions[p]:
            c = cache.get(r["id"], {})
            counts[c.get("cat", "?")] = counts.get(c.get("cat", "?"), 0) + 1
            translations[p].append({"box": r["box"], "label": r["label"], "cat": c.get("cat"), "src": c.get("en"),
                                    "id": c.get("tr"), "translated": c.get("cat") in cats})
    tfile = (ch_dir / "translations.json") if write_translations else (out_dir / "translations.json")
    tfile.write_text(json.dumps(translations, ensure_ascii=False, indent=1), encoding="utf-8")
    used = dict(USAGE)
    mdl = model or settings()["glm_model"]
    price = PRICES.get(mdl)
    if price and used["prompt_tokens"]:
        used["cost_usd"] = round(used["prompt_tokens"] / 1e6 * price[0] + used["completion_tokens"] / 1e6 * price[1], 5)
    log(f"Selesai: {len(pages)} halaman. Kategori: {counts}. Pemakaian: {used}")
    return {"pages": len(pages), "requests": len(batches), "categories": counts, "usage": used}


def compare(ch_dir: Path, pages: list[str], models: list[dict], log=print) -> dict:
    """Terjemahkan halaman yang sama dengan beberapa model -> ch_dir/compare/<label>/NNN.webp."""
    out = {}
    for m in models:
        label = re.sub(r"[^a-zA-Z0-9.-]+", "_", f"{m['provider']}-{m['model']}")
        log(f"Bandingkan: {label}")
        r = process_chapter(ch_dir, pages_only=pages, out_name=f"compare/{label}",
                            cache_name=f"compare/{label}.cache.json", provider=m["provider"], model=m["model"],
                            write_translations=False, log=log)
        out[label] = r
    return out
