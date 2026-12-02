"""Area teks per halaman: urutan baca, pasangan balon, dan kunci stabil.

`page_regions` disalin PERSIS dari collector/glm_stage.py (D6 di docs/worker-design.md): urutan dan ID prompt
"<hal>-<n>" tidak boleh berubah karena menentukan isi permintaan ke GLM. Yang baru hanya `region_key` (D7),
kunci penyimpanan yang tidak bergantung pada urutan.
"""

from __future__ import annotations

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


def region_key(page_idx: int, box, label: str) -> str:
    """Kunci stabil satu area teks: "<idx>:<label>:<x0>,<y0>,<x1>,<y1>". Sama selama deteksinya sama.

    Label ikut karena NMS hanya menggabungkan kotak berlabel sama: detektor bisa mengembalikan kotak identik
    sebagai text_bubble DAN text_free (terjadi di ch-15 hal. 61), dan keduanya menjadi region terpisah.
    """
    x0, y0, x1, y1 = (int(v) for v in box)
    return f"{int(page_idx)}:{label}:{x0},{y0},{x1},{y1}"


def score_of(info: dict, box, label: str) -> float | None:
    for d in info["dets"]:
        if d["box"] == box and d["label"] == label:
            return d["score"]
    return None
