"""Pipeline penerjemah komik: raw/NNN.webp -> id/NNN.webp

1. Deteksi & baca teks (EasyOCR, GPU bila ada)
2. Kelompokkan baris jadi satu balon teks
3. Terjemahkan EN -> ID (NLLB-200, satu batch per halaman)
4. Hapus teks asli (isi warna latar / inpaint)
5. Tulis teks Indonesia, ukuran font menyesuaikan kotak
6. Simpan id/NNN.webp + translations.json, perbarui status di manifest & library.json

Dipakai dari notebook Colab, tapi bisa juga dijalankan di PC (CPU, lebih lambat).
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_URL = "https://github.com/google/fonts/raw/main/ofl/comicneue/ComicNeue-Bold.ttf"
FONT_CACHE = Path(os.environ.get("PT_FONT", Path.home() / ".cache" / "personal-translator" / "ComicNeue-Bold.ttf"))

MIN_CONF = 0.15          # baris OCR di bawah ini diabaikan
UPPERCASE = True         # komik Inggris umumnya huruf kapital; samakan gayanya
LETTER_RE = re.compile(r"[A-Za-z]")


# --------------------------------------------------------------------------- data

@dataclass
class Line:
    box: tuple[int, int, int, int]  # x0, y0, x1, y1
    text: str
    conf: float


@dataclass
class Bubble:
    lines: list[Line] = field(default_factory=list)
    translation: str = ""
    region: object = None  # (mask, bbox) balon bila terdeteksi
    shared: bool = False   # True bila satu area berisi beberapa balon yang menempel

    @property
    def box(self) -> tuple[int, int, int, int]:
        xs0, ys0, xs1, ys1 = zip(*(l.box for l in self.lines))
        return min(xs0), min(ys0), max(xs1), max(ys1)

    @property
    def text(self) -> str:
        return " ".join(l.text for l in self.lines)

    @property
    def line_h(self) -> float:
        return float(np.median([l.box[3] - l.box[1] for l in self.lines]))


# --------------------------------------------------------------------------- models

LLM_SYSTEM = (
    "Kamu penerjemah komik profesional dari bahasa Inggris ke bahasa Indonesia. "
    "Input adalah daftar teks balon dari SATU halaman komik, urut sesuai urutan baca. "
    "Teks berasal dari OCR sehingga bisa ada salah huruf atau simbol aneh; perbaiki dari konteks. "
    "Terjemahkan ke bahasa Indonesia percakapan sehari-hari yang natural (gaya remaja, boleh 'aku/kamu', "
    "'nggak', 'kok', 'sih' bila cocok), singkat agar muat di balon. Pertahankan nama orang, '...', '~', '!' dan '?'. "
    "Balas HANYA dengan JSON array string, jumlah elemen sama persis dengan input, tanpa penjelasan."
)


VLM_SYSTEM = (
    "Kamu penerjemah komik/webtoon profesional dari bahasa Inggris ke bahasa Indonesia. "
    "Kamu menerima beberapa GAMBAR potongan balon teks dari SATU halaman komik, berurutan sesuai urutan baca, "
    "masing-masing disertai tebakan OCR yang sering salah huruf. Untuk setiap gambar: "
    "(1) baca teks bahasa Inggrisnya dengan teliti LANGSUNG dari gambar (tebakan OCR hanya bantuan), "
    "(2) terjemahkan ke bahasa Indonesia percakapan yang natural, sesuai konteks percakapan dan halaman sebelumnya, "
    "cukup singkat agar muat di balon. Jangan menambah informasi yang tidak ada di teks. "
    "Pertahankan nama orang, '...', '~', '!', '?'. Suara/efek pendek (mis. 'HUH?!', 'UHM...') boleh disesuaikan. "
    "Balas HANYA dengan JSON array berisi objek {\"no\": nomor, \"en\": teks Inggris, \"id\": terjemahan}, "
    "satu objek untuk setiap gambar, urut, tanpa penjelasan."
)
DEFAULT_STYLE = (
    "Gunakan bahasa santai anak SMA yang konsisten: 'aku' dan 'kamu' antar teman sebaya (bukan 'saya/anda', "
    "bukan 'gue/lo' kecuali tokohnya memang kasar/gaul). Boleh pakai 'nggak', 'kok', 'sih', 'dong', 'ya'."
)


class Models:
    """OCR (EasyOCR) + penerjemah.

    translator="llm"  : LLM instruksi (default Qwen2.5-7B-Instruct 4-bit di GPU). Paham konteks satu halaman
                        dan bisa membetulkan salah baca OCR. Butuh GPU (Colab T4 cukup).
    translator="nllb" : NLLB-200 600M. Cepat & ringan, tapi kalimat per kalimat tanpa konteks.
    Bila LLM gagal dimuat / jawabannya tidak bisa dibaca, otomatis memakai NLLB.
    """

    def __init__(self, translator: str = "vlm", llm_name: str = "Qwen/Qwen2.5-7B-Instruct",
                 nllb_name: str = "facebook/nllb-200-distilled-600M", gpu: bool | None = None, log=print,
                 vlm_name: str = "aisingapore/Qwen-SEA-LION-v4-8B-VL"):
        import easyocr
        import torch

        self.gpu = torch.cuda.is_available() if gpu is None else gpu
        self.reader = easyocr.Reader(["en"], gpu=self.gpu, verbose=False)
        self.mode = translator if (translator not in ("llm", "vlm") or self.gpu) else "nllb"
        self.vlm_name = vlm_name
        self._vlm = self._proc = None
        self.glossary: dict = {}
        self.llm_name, self.nllb_name, self.log = llm_name, nllb_name, log
        self._tok = self._mt = None
        self._ltok = self._llm = None
        self.context: list[str] = []  # terjemahan halaman sebelumnya, untuk konsistensi

    # ---- NLLB
    def _load_nllb(self):
        if self._mt is None:
            import torch
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            self._tok = AutoTokenizer.from_pretrained(self.nllb_name, src_lang="eng_Latn")
            self._mt = AutoModelForSeq2SeqLM.from_pretrained(
                self.nllb_name, torch_dtype=torch.float16 if self.gpu else torch.float32
            )
            if self.gpu:
                self._mt = self._mt.cuda()
            self._mt.eval()

    def translate_nllb(self, texts: list[str]) -> list[str]:
        import torch

        self._load_nllb()
        enc = self._tok(texts, return_tensors="pt", padding=True, truncation=True, max_length=256)
        if self.gpu:
            enc = {k: v.cuda() for k, v in enc.items()}
        with torch.no_grad():
            out = self._mt.generate(**enc, forced_bos_token_id=self._tok.convert_tokens_to_ids("ind_Latn"),
                                    max_new_tokens=200, max_length=None, num_beams=4)
        return self._tok.batch_decode(out, skip_special_tokens=True)

    # ---- LLM
    def _load_llm(self):
        if self._llm is None:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

            q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16,
                                   bnb_4bit_quant_type="nf4")
            self._ltok = AutoTokenizer.from_pretrained(self.llm_name)
            self._llm = AutoModelForCausalLM.from_pretrained(self.llm_name, quantization_config=q, device_map="auto")
            self._llm.eval()

    def translate_llm(self, texts: list[str]) -> list[str]:
        import torch

        self._load_llm()
        user = json.dumps(texts, ensure_ascii=False)
        if self.context:
            user = ("Konteks (terjemahan halaman sebelumnya, jangan diterjemahkan ulang): "
                    + json.dumps(self.context[-6:], ensure_ascii=False) + "\n\nTerjemahkan: " + user)
        msgs = [{"role": "system", "content": LLM_SYSTEM}, {"role": "user", "content": user}]
        # tokenize=False -> string; cara ini sama di semua versi transformers (v5 mengembalikan dict bila tokenize=True)
        prompt = self._ltok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False)
        enc = self._ltok(prompt, return_tensors="pt").to(self._llm.device)
        n_in = enc["input_ids"].shape[1]
        with torch.no_grad():
            out = self._llm.generate(**enc, max_new_tokens=80 + 60 * len(texts), do_sample=False,
                                     pad_token_id=self._ltok.eos_token_id)
        reply = self._ltok.decode(out[0, n_in:], skip_special_tokens=True).strip()
        m = re.search(r"\[.*\]", reply, re.S)
        arr = json.loads(m.group(0)) if m else None
        if not isinstance(arr, list) or len(arr) != len(texts) or not all(isinstance(x, str) for x in arr):
            raise ValueError(f"jawaban LLM tidak valid: {reply[:200]}")
        return [x.strip() for x in arr]

    # ---- VLM (baca gambar balon + terjemah sekaligus)
    def _load_vlm(self):
        if self._vlm is None:
            import torch
            from transformers import AutoProcessor, BitsAndBytesConfig

            try:
                from transformers import Qwen3VLForConditionalGeneration as VLM
            except ImportError:
                from transformers import AutoModelForImageTextToText as VLM
            q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16,
                                   bnb_4bit_quant_type="nf4")
            self._proc = AutoProcessor.from_pretrained(self.vlm_name)
            self._vlm = VLM.from_pretrained(self.vlm_name, quantization_config=q, device_map="auto",
                                            torch_dtype=torch.float16)
            self._vlm.eval()

    def _vlm_generate(self, messages, max_new_tokens: int) -> str:
        import torch

        inputs = self._proc.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                                return_dict=True, return_tensors="pt").to(self._vlm.device)
        with torch.no_grad():
            out = self._vlm.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
        new = out[0, inputs["input_ids"].shape[1]:]
        return self._proc.decode(new, skip_special_tokens=True).strip()

    def _style_text(self) -> str:
        g = self.glossary or {}
        parts = [g.get("style") or DEFAULT_STYLE]
        if g.get("names"):
            parts.append("Nama tokoh (tulis persis begini): " + ", ".join(g["names"]))
        if g.get("terms"):
            parts.append("Istilah tetap: " + "; ".join(f"{k} = {v}" for k, v in g["terms"].items()))
        if g.get("notes"):
            parts.append("Catatan cerita: " + g["notes"])
        return "\n".join(parts)

    def read_translate_vlm(self, crops, hints: list[str]) -> list[tuple[str, str]]:
        """crops: potongan gambar PIL per balon; hints: tebakan OCR. Hasil: [(en, id), ...] sejajar crops."""
        self._load_vlm()
        content = []
        for i, (c, h) in enumerate(zip(crops, hints), 1):
            content.append({"type": "text", "text": f"Gambar {i} (tebakan OCR: {h})"})
            content.append({"type": "image", "image": c})
        tail = f"Aturan gaya:\n{self._style_text()}\n"
        if self.context:
            tail += "Konteks (terjemahan sebelumnya, JANGAN diterjemahkan ulang): " + json.dumps(
                self.context[-8:], ensure_ascii=False) + "\n"
        tail += f"Sekarang balas JSON array untuk {len(crops)} gambar di atas."
        content.append({"type": "text", "text": tail})
        messages = [{"role": "system", "content": [{"type": "text", "text": VLM_SYSTEM}]},
                    {"role": "user", "content": content}]
        last = None
        for _ in range(2):
            reply = self._vlm_generate(messages, 120 + 90 * len(crops))
            try:
                m = re.search(r"\[.*\]", reply, re.S)
                arr = json.loads(m.group(0)) if m else None
                if not isinstance(arr, list):
                    raise ValueError("bukan JSON array")
                by_no = {}
                for k, o in enumerate(arr, 1):
                    if isinstance(o, dict) and isinstance(o.get("id"), str):
                        by_no[int(o.get("no", k))] = (str(o.get("en", "")).strip(), o["id"].strip())
                if len(by_no) < len(crops):
                    raise ValueError(f"jumlah jawaban {len(by_no)} dari {len(crops)}")
                res = [by_no[i] for i in range(1, len(crops) + 1)]
                self.context = (self.context + [t for _, t in res])[-12:]
                return res
            except Exception as e:  # noqa: BLE001
                last = f"{type(e).__name__}: {e} | {reply[:200]}"
        raise ValueError(f"jawaban VLM tidak valid: {last}")

    def translate_text_vlm(self, texts: list[str]) -> list[str]:
        """Cadangan teks saja dengan model VLM yang sama (tanpa memuat model lain)."""
        self._load_vlm()
        user = (f"Aturan gaya:\n{self._style_text()}\nTerjemahkan JSON array ini ke bahasa Indonesia, "
                f"balas JSON array string dengan jumlah sama: " + json.dumps(texts, ensure_ascii=False))
        messages = [{"role": "system", "content": [{"type": "text", "text": LLM_SYSTEM}]},
                    {"role": "user", "content": [{"type": "text", "text": user}]}]
        reply = self._vlm_generate(messages, 80 + 60 * len(texts))
        m = re.search(r"\[.*\]", reply, re.S)
        arr = json.loads(m.group(0)) if m else None
        if not isinstance(arr, list) or len(arr) != len(texts):
            raise ValueError(f"jawaban VLM (teks) tidak valid: {reply[:200]}")
        return [str(x).strip() for x in arr]

    def translate(self, texts: list[str]) -> list[str]:
        if not texts:
            return []
        if self.mode == "vlm":
            try:
                return self.translate_text_vlm(texts)
            except Exception as e:  # noqa: BLE001
                self.log(f"  (VLM teks gagal: {type(e).__name__}: {str(e)[:150]} -> NLLB)")
                return self.translate_nllb(texts)
        if self.mode == "llm":
            try:
                res = self.translate_llm(texts)
                self.context = (self.context + res)[-12:]
                return res
            except Exception as e:  # noqa: BLE001
                import traceback

                self.log(f"  (LLM gagal: {type(e).__name__}: {str(e)[:200]} -> pakai NLLB untuk halaman ini)")
                if not getattr(self, "_tb_logged", False):  # traceback lengkap sekali saja
                    self.log(traceback.format_exc()[-1500:])
                    self._tb_logged = True
                if self._llm is None:
                    self.mode = "nllb"
        return self.translate_nllb(texts)


# --------------------------------------------------------------------------- OCR + grouping

def ocr_lines(reader, img: np.ndarray) -> list[Line]:
    res = reader.readtext(img, paragraph=False, width_ths=0.7, text_threshold=0.5, low_text=0.3, mag_ratio=1.5)
    lines = []
    for pts, text, conf in res:
        text = text.strip()
        if conf < MIN_CONF or not text:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        lines.append(Line((int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))), text, float(conf)))
    lines.sort(key=lambda l: (l.box[1], l.box[0]))
    return lines


def group_bubbles(lines: list[Line]) -> list[Bubble]:
    """Gabungkan baris yang bertumpuk vertikal & rata tengah (teks balon selalu rata tengah)."""
    bubbles: list[Bubble] = []
    for ln in lines:
        lh = ln.box[3] - ln.box[1]
        lw = ln.box[2] - ln.box[0]
        cx = (ln.box[0] + ln.box[2]) / 2
        target = None
        for b in bubbles:
            last = b.lines[-1]
            gap = ln.box[1] - last.box[3]
            lcx = (last.box[0] + last.box[2]) / 2
            wmax = max(lw, last.box[2] - last.box[0])
            if -lh * 0.5 <= gap <= max(lh, b.line_h) * 0.75 and abs(cx - lcx) <= wmax * 0.22 + lh * 0.5:
                target = b
                break
        if target:
            target.lines.append(ln)
        else:
            bubbles.append(Bubble([ln]))
    bubbles.sort(key=lambda b: (b.box[1], b.box[0]))
    return bubbles


def needs_translation(text: str) -> bool:
    t = text.replace(" ", "")
    letters = LETTER_RE.findall(t)
    return len(letters) >= 2 and len(letters) / max(1, len(t)) >= 0.5


_CONTR = {"im": "I'm", "dont": "don't", "cant": "can't", "wont": "won't", "didnt": "didn't", "isnt": "isn't",
          "youre": "you're", "thats": "that's", "whats": "what's", "ill": "I'll", "ive": "I've", "doesnt": "doesn't"}


def clean_source(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    t = t.replace("¡", "").replace("¿", "")
    t = re.sub(r"_+|…", "...", t)                    # EasyOCR membaca titik-titik sebagai "_"
    t = re.sub(r"[{}|\\]", "", t)
    # komik ditulis kapital (OCR sering campur besar-kecil) -> jadikan kalimat biasa
    t = t.lower()
    t = re.sub(r"\?[l1i]\b", "?!", t)                  # "?!" sering terbaca "?l"
    # "SORRY!" terbaca "sorryl"/"sorryz" di akhir teks (hanya setelah huruf yang jarang diikuti 'l')
    t = re.sub(r"(?<=[a-z][a-z][yhtkdsgnp])l$|(?<=[a-z]{2}[eyo])z$", "!", t)
    t = re.sub(r"\s+([,.!?])", r"\1", t)
    t = re.sub(r"\b(" + "|".join(_CONTR) + r")\b", lambda m: _CONTR[m.group(1)], t)
    t = re.sub(r"\bi\b", "I", t)
    t = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
    return t


# --------------------------------------------------------------------------- erase + render

def _font(size: int) -> ImageFont.FreeTypeFont:
    if not FONT_CACHE.exists():
        FONT_CACHE.parent.mkdir(parents=True, exist_ok=True)
        try:
            urllib.request.urlretrieve(FONT_URL, FONT_CACHE)
        except Exception:
            pass
    for f in (FONT_CACHE, "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(str(f), size)
        except OSError:
            continue
    return ImageFont.load_default()


def erase_lines(img: np.ndarray, lines: list[Line], pad: int = 4) -> np.ndarray:
    """Hapus semua teks asli. Latar polos -> isi warna median; latar ramai -> inpaint OpenCV."""
    import cv2

    h, w = img.shape[:2]
    rough = np.zeros((h, w), np.uint8)
    for ln in lines:
        x0, y0, x1, y1 = ln.box
        m = np.zeros((h, w), np.uint8)
        m[max(0, y0 - pad):min(h, y1 + pad), max(0, x0 - pad):min(w, x1 + pad)] = 255
        ring = cv2.dilate(m, np.ones((9, 9), np.uint8)) & ~m
        border = img[ring > 0]
        if len(border) and border.std(axis=0).mean() < 22:
            img[m > 0] = np.median(border, axis=0).astype(np.uint8)
        else:
            rough |= m
    if rough.any():
        img[:] = cv2.inpaint(img, rough, 5, cv2.INPAINT_TELEA)
    return img


def bubble_region(clean: np.ndarray, box) -> tuple[np.ndarray | None, tuple[int, int, int, int] | None]:
    """Cari area balon di sekitar teks (flood fill dari tengah teks pada gambar yang sudah bersih).
    Mengembalikan (mask, bbox) atau (None, None) bila teks berada di latar terbuka."""
    import cv2

    h, w = clean.shape[:2]
    x0, y0, x1, y1 = box
    cx, cy = int((x0 + x1) / 2), int((y0 + y1) / 2)
    mask = np.zeros((h + 2, w + 2), np.uint8)
    flags = 4 | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | (255 << 8)
    cv2.floodFill(clean.copy(), mask, (cx, cy), 0, (14, 14, 14), (14, 14, 14), flags)
    m = mask[1:-1, 1:-1]
    area = int((m > 0).sum())
    if area < (x1 - x0) * (y1 - y0) * 0.8 or area > h * w * 0.25:
        return None, None
    ys, xs = np.nonzero(m)
    bx0, by0, bx1, by1 = int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())
    # balon menyentuh tepi gambar di 3 sisi -> kemungkinan latar panel, bukan balon
    if (bx0 <= 1) + (by0 <= 1) + (bx1 >= w - 2) + (by1 >= h - 2) >= 2:
        return None, None
    return m, (bx0, by0, bx1, by1)


def _inside(m: np.ndarray, x: int, y: int) -> bool:
    h, w = m.shape
    return 0 <= x < w and 0 <= y < h and m[y, x] > 0


def text_rect(clean: np.ndarray, bubble: Bubble) -> tuple[int, int, int, int]:
    """Kotak tempat menulis terjemahan. Di balon: mulai dari area teks asli (pasti di dalam balon),
    lalu tiap sisi diperluas selama seluruh tepinya masih di dalam balon (dengan jarak aman dari garis).
    Di latar terbuka: area teks asli diperlebar sedikit."""
    x0, y0, x1, y1 = bubble.box
    if bubble.region is None:
        grow = int(min((x1 - x0) * 0.3, 100))
        return max(0, x0 - grow // 2), y0, min(clean.shape[1], x1 + grow // 2), y1 + int(bubble.line_h * 0.6)
    import cv2

    m, (bx0, by0, bx1, by1) = bubble.region
    safe = cv2.erode(m, np.ones((15, 15), np.uint8))  # jaga jarak ~7px dari garis balon
    lim_x = int((x1 - x0) * 0.6 + 60) if bubble.shared else 10_000
    lim_y = int(bubble.line_h * 1.5) if bubble.shared else 10_000

    def edge_ok(xa, ya, xb, yb):
        n = max(2, int(max(abs(xb - xa), abs(yb - ya)) / 6))
        for t in np.linspace(0, 1, n):
            x, y = int(xa + (xb - xa) * t), int(ya + (yb - ya) * t)
            if not _inside(safe, x, y):
                return False
        return True

    ox0, oy0, ox1, oy1 = x0, y0, x1, y1
    step = 4
    grew = True
    while grew:
        grew = False
        if x0 - step >= bx0 and ox0 - x0 < lim_x and edge_ok(x0 - step, y0, x0 - step, y1):
            x0 -= step; grew = True
        if x1 + step <= bx1 and x1 - ox1 < lim_x and edge_ok(x1 + step, y0, x1 + step, y1):
            x1 += step; grew = True
        if y0 - step >= by0 and oy0 - y0 < lim_y and edge_ok(x0, y0 - step, x1, y0 - step):
            y0 -= step; grew = True
        if y1 + step <= by1 and y1 - oy1 < lim_y and edge_ok(x0, y1 + step, x1, y1 + step):
            y1 += step; grew = True
    return x0, y0, x1, y1


def erase_in_bubble(img: np.ndarray, region, lines: list[Line], pad: int = 6) -> None:
    """Hapus teks di dalam balon dengan warna balon, hanya di bagian dalam (garis balon tidak tersentuh)."""
    import cv2

    m, _ = region
    filled = m.copy()
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(filled, cnts, -1, 255, -1)
    interior = cv2.erode(filled, np.ones((7, 7), np.uint8)) > 0
    color = np.median(img[m > 0], axis=0).astype(np.uint8)
    h, w = m.shape
    box = np.zeros((h, w), bool)
    for ln in lines:
        x0, y0, x1, y1 = ln.box
        px = pad + int((y1 - y0) * 0.9)  # OCR sering tidak mencakup tanda baca di ujung baris
        box[max(0, y0 - pad):min(h, y1 + pad), max(0, x0 - px):min(w, x1 + px)] = True
    img[box & interior] = color


def clean_bubble(img: np.ndarray, region) -> None:
    """Bersihkan sisa coretan teks di dalam balon: isi lubang kecil di mask balon dengan warna balon."""
    import cv2

    m, _ = region
    filled = m.copy()
    cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(filled, cnts, -1, 255, -1)
    holes = (filled > 0) & (m == 0)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(holes.astype(np.uint8), 8)
    color = np.median(img[m > 0], axis=0).astype(np.uint8)
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 2500 and max(w, h) < 160:
            img[lab == i] = color


def bg_color(clean: np.ndarray, rect) -> tuple[int, int, int]:
    x0, y0, x1, y1 = rect
    patch = clean[max(0, y0):y1, max(0, x0):x1]
    return tuple(int(c) for c in np.median(patch.reshape(-1, 3), axis=0)) if patch.size else (255, 255, 255)


def _wrap(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def render_text(pil: Image.Image, rect, line_h: float, text: str, bg: tuple[int, int, int]) -> None:
    draw = ImageDraw.Draw(pil)
    x0, y0, x1, y1 = rect
    max_w, max_h = x1 - x0, y1 - y0
    size = int(min(line_h * 1.0, 56))
    lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
    color = (20, 20, 20) if lum > 110 else (245, 245, 245)
    while True:
        font = _font(size)
        lines = _wrap(draw, text, font, max_w)
        lh = int(size * 1.12)
        fits = lh * len(lines) <= max_h and all(draw.textlength(l, font=font) <= max_w for l in lines)
        if fits or size <= 17:
            break
        size -= 1
    total_h = lh * len(lines)
    y = int((y0 + y1) / 2 - total_h / 2)
    for l in lines:
        tw = draw.textlength(l, font=font)
        draw.text((int((x0 + x1) / 2 - tw / 2), y), l, font=font, fill=color)
        y += lh


# --------------------------------------------------------------------------- per halaman / chapter

def group_by_bubble(clean: np.ndarray, lines: list[Line]) -> list[Bubble]:
    """Baris di dalam balon yang sama digabung. Baris di latar terbuka dikelompokkan berdasarkan jarak."""
    regions: list[tuple[np.ndarray, tuple]] = []
    groups: dict[int, list[Line]] = {}
    loose: list[Line] = []
    for ln in lines:
        cx, cy = (ln.box[0] + ln.box[2]) // 2, (ln.box[1] + ln.box[3]) // 2
        hit = next((i for i, (m, _) in enumerate(regions) if m[cy, cx]), None)
        if hit is None:
            m, bb = bubble_region(clean, ln.box)
            if m is None:
                loose.append(ln)
                continue
            regions.append((m, bb))
            hit = len(regions) - 1
        groups.setdefault(hit, []).append(ln)
    bubbles = []
    for i, ls in groups.items():
        clusters = group_bubbles(sorted(ls, key=lambda l: (l.box[1], l.box[0])))
        for b in clusters:
            b.region = regions[i]
            b.shared = len(clusters) > 1
            bubbles.append(b)
    for b in group_bubbles(loose):
        b.region = None
        bubbles.append(b)
    bubbles.sort(key=lambda b: (b.box[1], b.box[0]))
    return bubbles


def translate_page(models: Models, src: Path, dst: Path) -> list[dict]:
    pil = Image.open(src).convert("RGB")
    img = np.array(pil)
    lines = ocr_lines(models.reader, img)
    keep = [l for l in lines if needs_translation(l.text) or re.search(r"[.?!]{2,}|_", l.text)]
    clean = erase_lines(img.copy(), keep)          # hanya untuk mendeteksi bentuk balon
    bubbles = [b for b in group_by_bubble(clean, keep) if needs_translation(b.text)]
    # balon yang hanya berisi "..." dibiarkan seperti aslinya
    final = img.copy()
    regions = {}
    for b in bubbles:
        if b.region is not None:
            regions.setdefault(id(b.region), (b.region, []))[1].extend(b.lines)
    for reg, ls in regions.values():
        erase_in_bubble(final, reg, ls)
        clean_bubble(final, reg)
    loose = [l for b in bubbles if b.region is None for l in b.lines]
    if loose:
        final = erase_lines(final, loose, pad=6)
    sources = [clean_source(b.text) for b in bubbles]
    outs = None
    if bubbles and models.mode == "vlm":
        crops = []
        for b in bubbles:
            x0, y0, x1, y1 = b.box
            pad = int(b.line_h * 0.8) + 8
            crops.append(pil.crop((max(0, x0 - pad), max(0, y0 - pad), min(pil.width, x1 + pad),
                                   min(pil.height, y1 + pad))))
        try:
            pairs = models.read_translate_vlm(crops, sources)
            sources = [en or src for (en, _), src in zip(pairs, sources)]
            outs = [t for _, t in pairs]
        except Exception as e:  # noqa: BLE001
            models.log(f"  (VLM gambar gagal: {str(e)[:200]} -> terjemah teks OCR)")
    if outs is None:
        outs = models.translate(sources)
    out = Image.fromarray(final)
    for b, t in zip(bubbles, outs):
        b.translation = t.upper() if UPPERCASE else t
        render_text(out, text_rect(final, b), b.line_h, b.translation, bg_color(final, b.box))
    dst.parent.mkdir(parents=True, exist_ok=True)
    out.save(dst, "WEBP", quality=88)
    return [{"box": list(b.box), "ocr": b.text, "src": src, "id": b.translation}
            for b, src in zip(bubbles, sources)]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rw_json(path: Path, update):
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    update(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def set_status(library: Path, ch_dir: Path, status: str, **extra) -> None:
    ts = _now()

    def upd_manifest(m):
        m["status"] = status
        m["updated_at"] = ts
        m.update(extra)

    _rw_json(ch_dir / "manifest.json", upd_manifest)
    m = json.loads((ch_dir / "manifest.json").read_text(encoding="utf-8"))

    def upd_index(idx):
        s = idx.setdefault("series", {}).setdefault(m["series"], {"title": m.get("series_title", m["series"]), "chapters": {}})
        c = s["chapters"].setdefault(m["chapter"], {"folder": m["folder"], "pages": m["page_count"]})
        c["status"] = status
        c["updated_at"] = ts
        s["updated_at"] = ts
        idx["updated_at"] = ts

    _rw_json(library / "library.json", upd_index)


def translate_chapter(models: Models, library: Path, ch_dir: Path, overwrite: bool = False, log=print) -> dict:
    raw = sorted((ch_dir / "raw").glob("*.*"))
    out_dir = ch_dir / "id"
    gfile = ch_dir.parent / "glossary.json"
    models.glossary = json.loads(gfile.read_text(encoding="utf-8")) if gfile.exists() else {}
    set_status(library, ch_dir, "translating")
    t0 = time.time()
    results = {}
    for i, src in enumerate(raw, 1):
        dst = out_dir / (src.stem + ".webp")
        if dst.exists() and not overwrite:
            continue
        try:
            results[src.stem] = translate_page(models, src, dst)
        except Exception as e:  # noqa: BLE001
            log(f"  ! {src.name}: {e}")
            Image.open(src).convert("RGB").save(dst, "WEBP", quality=88)  # jangan sampai halaman hilang
            results[src.stem] = {"error": str(e)}
        log(f"  {i}/{len(raw)} {src.name}: {len(results[src.stem]) if isinstance(results[src.stem], list) else 'error'} balon")
    tpath = ch_dir / "translations.json"
    old = json.loads(tpath.read_text(encoding="utf-8")) if tpath.exists() else {}
    old.update(results)
    tpath.write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")
    secs = round(time.time() - t0, 1)
    set_status(library, ch_dir, "translated", translated_pages=len(list(out_dir.glob("*.webp"))), translate_seconds=secs)
    log(f"Selesai {ch_dir.name}: {secs} detik")
    return {"chapter": ch_dir.name, "seconds": secs}


def make_pdf(ch_dir: Path, library: Path, log=print) -> Path:
    """Gabungkan id/*.webp jadi satu PDF agar bisa langsung dibaca di aplikasi Google Drive (HP)."""
    pages = sorted((ch_dir / "id").glob("*.webp"))
    m = json.loads((ch_dir / "manifest.json").read_text(encoding="utf-8"))
    out_dir = library / "_baca"
    out_dir.mkdir(parents=True, exist_ok=True)
    title = re.sub(r'[\\/:*?"<>|]', "", m.get("series_title") or m["series"])
    pdf = out_dir / f"{title} - Ch {m['chapter']} (ID).pdf"
    imgs = [Image.open(p).convert("RGB") for p in pages]
    imgs[0].save(pdf, "PDF", save_all=True, append_images=imgs[1:], resolution=150, quality=85)
    log(f"PDF: {pdf}")
    return pdf


def pending_chapters(library: Path) -> list[Path]:
    out = []
    for mf in sorted(library.glob("*/ch-*/manifest.json")):
        m = json.loads(mf.read_text(encoding="utf-8"))
        if m.get("status") in ("collected", "translating"):
            out.append(mf.parent)
    return out
