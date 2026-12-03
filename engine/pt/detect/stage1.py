"""Tahap 1 (GPU, Kaggle): deteksi teks & balon + hapus teks (inpainting).

- Detektor: ogkalu/comic-text-and-bubble-detector (RT-DETR v2, Apache-2.0)
  kelas: bubble, text_bubble (teks di dalam balon), text_free (teks di luar balon).
  Halaman webtoon yang tinggi dipotong vertikal (seperti data latihnya) lalu digabung dengan NMS.
- Inpainting: LaMa (big-lama, TorchScript) per area teks -> versi halaman tanpa teks ("clean").

Output per halaman: clean/NNN.webp dan entri di det.json:
  {"NNN": {"w":..,"h":..,"dets":[{"box":[x0,y0,x1,y1],"label":"text_bubble","score":0.93}, ...]}}
Pemilihan teks mana yang benar-benar diganti dilakukan di tahap 2 (PC); tahap 2 hanya menempelkan
piksel "clean" di area teks yang diterjemahkan, jadi logo/SFX yang dilewati tetap asli.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

DETECTOR = "ogkalu/comic-text-and-bubble-detector"
LAMA_URL = "https://github.com/enesmsahin/simple-lama-inpainting/releases/download/v0.1.0/big-lama.pt"
LAMA_PATH = Path(os.environ.get("PT_LAMA", Path.home() / ".cache" / "personal-translator" / "big-lama.pt"))


class Stage1:
    # Beberapa chapter bisa memakai satu instance bersamaan (thread). Bila GPU kehabisan memori, halaman itu
    # diulang sendirian di bawah kunci ini (chapter lain menunggu sebentar) alih-alih membuat chapter gagal.
    _oom_lock = threading.Lock()

    def __init__(self, device: str | None = None, threshold: float = 0.35, log=print):
        import torch
        from transformers import AutoImageProcessor

        try:
            from transformers import RTDetrV2ForObjectDetection as Det
        except ImportError:
            from transformers import AutoModelForObjectDetection as Det
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.threshold = threshold
        self.log = log
        self.proc = AutoImageProcessor.from_pretrained(DETECTOR)
        self.det = Det.from_pretrained(DETECTOR).to(self.device).eval()
        self.id2label = {int(k): v for k, v in self.det.config.id2label.items()}
        if not LAMA_PATH.exists():
            LAMA_PATH.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(LAMA_URL, LAMA_PATH)
        self.lama = torch.jit.load(str(LAMA_PATH), map_location=self.device).eval()

    # ------------------------------------------------------------------ deteksi
    def _detect_tile(self, img: Image.Image):
        torch = self.torch
        inputs = self.proc(images=img, return_tensors="pt").to(self.device)
        with torch.no_grad():
            out = self.det(**inputs)
        res = self.proc.post_process_object_detection(out, target_sizes=[(img.height, img.width)],
                                                      threshold=self.threshold)[0]
        dets = []
        for box, lab, sc in zip(res["boxes"].tolist(), res["labels"].tolist(), res["scores"].tolist()):
            dets.append({"box": [int(round(v)) for v in box], "label": self.id2label.get(int(lab), str(lab)),
                         "score": round(float(sc), 3)})
        return dets

    def detect(self, img: Image.Image) -> list[dict]:
        w, h = img.size
        tile_h = int(w * 1.5)
        if h <= tile_h * 1.15:
            return _nms(self._detect_tile(img))
        step = int(tile_h * 0.75)
        dets = []
        y = 0
        while True:
            y1 = min(h, y + tile_h)
            y0 = max(0, y1 - tile_h)
            for d in self._detect_tile(img.crop((0, y0, w, y1))):
                x0, a, x1, b = d["box"]
                # buang kotak yang terpotong di tepi tile (kecuali tepi gambar), tile tetangga menangkapnya utuh
                if (a <= 2 and y0 > 0) or (b >= (y1 - y0) - 2 and y1 < h):
                    continue
                d["box"] = [x0, a + y0, x1, b + y0]
                dets.append(d)
            if y1 >= h:
                break
            y += step
        return _nms(dets)

    # ------------------------------------------------------------------ inpainting
    def _lama(self, img: np.ndarray, mask: np.ndarray) -> np.ndarray:
        torch = self.torch
        h, w = mask.shape
        ph, pw = (8 - h % 8) % 8, (8 - w % 8) % 8
        im = torch.from_numpy(img).float().permute(2, 0, 1)[None] / 255.0
        mk = torch.from_numpy((mask > 0).astype(np.float32))[None, None]
        if ph or pw:
            im = torch.nn.functional.pad(im, (0, pw, 0, ph), mode="reflect")
            mk = torch.nn.functional.pad(mk, (0, pw, 0, ph), mode="constant", value=0)
        with torch.no_grad():
            out = self.lama(im.to(self.device), mk.to(self.device))
        out = (out[0].permute(1, 2, 0).clamp(0, 1).cpu().numpy() * 255).astype(np.uint8)
        return out[:h, :w]

    def inpaint(self, img: Image.Image, dets: list[dict], pad: int = 4) -> Image.Image:
        arr = np.array(img.convert("RGB"))
        H, W = arr.shape[:2]
        out = arr.copy()
        for d in dets:
            if d["label"] == "bubble":
                continue
            x0, y0, x1, y1 = d["box"]
            x0, y0, x1, y1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
            mx, my = max(48, (x1 - x0) // 2), max(48, (y1 - y0) // 2)
            cx0, cy0, cx1, cy1 = max(0, x0 - mx), max(0, y0 - my), min(W, x1 + mx), min(H, y1 + my)
            crop = out[cy0:cy1, cx0:cx1]
            mask = np.zeros(crop.shape[:2], np.uint8)
            mask[y0 - cy0:y1 - cy0, x0 - cx0:x1 - cx0] = 255
            filled = self._lama(crop, mask)
            region = mask > 0
            crop[region] = filled[region]
            out[cy0:cy1, cx0:cx1] = crop
        return Image.fromarray(out)

    # ------------------------------------------------------------------ chapter
    def _page(self, img: Image.Image) -> tuple[list[dict], Image.Image]:
        try:
            with self._oom_lock:  # hanya menahan bila sedang ada halaman yang diulang karena OOM
                pass
            dets = self.detect(img)
            return dets, self.inpaint(img, dets)
        except RuntimeError as e:
            if "out of memory" not in str(e).lower():
                raise
            with self._oom_lock:
                self.torch.cuda.empty_cache()
                dets = self.detect(img)
                return dets, self.inpaint(img, dets)

    def process_chapter(self, raw_dir: Path, out_dir: Path, log=None, on_page=None) -> dict:
        """on_page(selesai, total) dipanggil sebelum halaman pertama dan setelah setiap halaman (progres)."""
        log = log or self.log
        out_dir.mkdir(parents=True, exist_ok=True)
        det_all = {}
        pages = sorted(p for p in raw_dir.iterdir() if p.suffix.lower() in (".webp", ".jpg", ".jpeg", ".png"))
        if on_page:
            on_page(0, len(pages))
        for i, p in enumerate(pages, 1):
            img = Image.open(p).convert("RGB")
            dets, clean = self._page(img)
            clean.save(out_dir / f"{p.stem}.webp", "WEBP", quality=92)
            det_all[p.stem] = {"w": img.width, "h": img.height, "dets": dets}
            n_txt = sum(1 for d in dets if d["label"] != "bubble")
            log(f"  {i}/{len(pages)} {p.name}: {n_txt} teks, {len(dets) - n_txt} balon")
            if on_page:
                on_page(i, len(pages))
        return det_all


def _iou(a, b) -> float:
    ix0, iy0, ix1, iy1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
    if not inter:
        return 0.0
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])  # noqa: E731
    return inter / min(area(a), area(b))


def _nms(dets: list[dict], thr: float = 0.6) -> list[dict]:
    keep: list[dict] = []
    for d in sorted(dets, key=lambda d: -d["score"]):
        if all(not (k["label"] == d["label"] and _iou(k["box"], d["box"]) > thr) for k in keep):
            keep.append(d)
    keep.sort(key=lambda d: (d["box"][1], d["box"][0]))
    return keep


def save_det(det_all: dict, path: Path) -> None:
    path.write_text(json.dumps(det_all, ensure_ascii=False), encoding="utf-8")
