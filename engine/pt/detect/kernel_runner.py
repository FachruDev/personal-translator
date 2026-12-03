"""Kode yang berjalan DI kernel Kaggle/Colab (docs/worker-design.md §4.1).

Kernel script Kaggle hanya satu file, jadi `build_source()` menggabungkan stage1.py (apa adanya) + RUNNER di bawah.
Satu-satunya kredensial di dalam kode adalah satu URL presigned (berumur pendek) ke manifest batch; manifest
berisi URL presigned GET raw dan PUT clean/det/result per chapter. Tidak ada secret .env yang ikut terkirim.

Paralel: `manifest["workers"]` chapter diproses bersamaan (thread). Satu instance model per GPU (T4 x2 -> 2),
chapter dibagi bergiliran ke GPU. Unduh/unggah, decode/encode gambar, dan GPU saling tumpang tindih. Hasil tiap
chapter (clean, det.json, result-<id>.json) diunggah begitu chapter itu selesai, jadi worker di PC bisa langsung
melanjutkan ke translate tanpa menunggu chapter lain.
"""

from __future__ import annotations

import json
from pathlib import Path

PLACEHOLDER = "__PT_MANIFEST_URL__"

RUNNER = r'''

# ============================================================================ runner (personal-translator)
import json as _json
import os as _os
import subprocess as _sp
import sys as _sys
import time as _time
import traceback as _tb
import urllib.request as _ur
from concurrent.futures import ThreadPoolExecutor as _Pool

MANIFEST_URL = __PT_MANIFEST_URL__


def _get(u):
    with _ur.urlopen(u, timeout=300) as r:
        return r.read()


def _put(u, data, ctype):
    req = _ur.Request(u, data=data, method="PUT", headers={"Content-Type": ctype})
    with _ur.urlopen(req, timeout=300) as r:
        return r.status


class _Progress:
    """Progres chapter untuk halaman Status (progress-<chapter>.json). Gagal menulis tidak menghentikan kerja."""

    def __init__(self, ch, device):
        self.url, self.device, self.last = ch.get("put_progress"), device, 0.0

    def __call__(self, phase, done=None, total=None, force=True):
        if not self.url or (not force and _time.time() - self.last < 5):
            return
        self.last = _time.time()
        try:
            _put(self.url, _json.dumps({"phase": phase, "done": done, "total": total,
                                        "device": self.device}).encode(), "application/json")
        except Exception:
            pass


def _chapter(ch, st, work, n, total):
    tag = ch["chapter_id"][:8]
    res = {"chapter_id": ch["chapter_id"], "ok": False, "device": st.device}
    prog = _Progress(ch, st.device)
    t1 = _time.time()
    try:
        raw = work / ch["chapter_id"] / "raw"
        clean = work / ch["chapter_id"] / "clean"
        raw.mkdir(parents=True, exist_ok=True)
        prog("download", 0, len(ch["pages"]))
        with _Pool(8) as ex:
            blobs = list(ex.map(lambda p: _get(p["get"]), ch["pages"]))
        for p, b in zip(ch["pages"], blobs):
            (raw / p["name"]).write_bytes(b)
        del blobs
        det = st.process_chapter(raw, clean, log=lambda s: print(f"[{tag}]", s, flush=True),
                                 on_page=lambda i, t: prog("scan", i, t, force=i in (0, t)))

        def _up(p):
            return _put(p["put_clean"], (clean / (Path(p["name"]).stem + ".webp")).read_bytes(), "image/webp")

        prog("upload", len(ch["pages"]), len(ch["pages"]))
        with _Pool(8) as ex:
            list(ex.map(_up, ch["pages"]))
        _put(ch["put_det"], _json.dumps(det).encode(), "application/json")
        res.update(ok=True, pages=len(det), seconds=round(_time.time() - t1, 1))
    except Exception as e:
        _tb.print_exc()
        res["error"] = repr(e)[:500]
        res["seconds"] = round(_time.time() - t1, 1)
    print(f"chapter {n}/{total}", ch["chapter_id"], res, flush=True)
    try:  # hasil per chapter langsung diunggah: worker di PC tidak menunggu chapter lain
        _put(ch["put_result"], _json.dumps(res).encode(), "application/json")
    except Exception:
        _tb.print_exc()
    return res


def _main():
    t0 = _time.time()
    if not _os.environ.get("PT_RUNNER_NO_PIP"):
        _sp.run([_sys.executable, "-m", "pip", "install", "-q", "transformers>=4.57"], check=False)
    m = _json.loads(_get(MANIFEST_URL))
    import torch as _torch
    n_gpu = _torch.cuda.device_count() if _torch.cuda.is_available() else 0
    devices = [f"cuda:{i}" for i in range(n_gpu)] or ["cpu"]
    stages = [Stage1(device=d, log=lambda s: print(s, flush=True)) for d in devices]
    chapters = m["chapters"]
    workers = max(1, min(int(m.get("workers") or 1), len(chapters)))
    print("batch", m["batch_id"], "perangkat", devices, "worker", workers, "chapter", len(chapters),
          "siap dalam", round(_time.time() - t0), "dtk", flush=True)
    work = Path(_os.environ.get("PT_RUNNER_WORK")
                or ("/kaggle/temp/pt" if Path("/kaggle").exists() else "/tmp/pt"))
    summary = {"batch_id": m["batch_id"], "devices": devices, "workers": workers,
               "setup_seconds": round(_time.time() - t0, 1), "chapters": []}
    if len(chapters) > workers:  # chapter yang belum kebagian worker: tandai "menunggu giliran"
        for ch in chapters[workers:]:
            _Progress(ch, None)("wait", 0, len(ch["pages"]))
    with _Pool(workers) as ex:
        futs = [ex.submit(_chapter, ch, stages[i % len(stages)], work, i + 1, len(chapters))
                for i, ch in enumerate(chapters)]
        summary["chapters"] = [f.result() for f in futs]
    summary["seconds"] = round(_time.time() - t0, 1)
    _put(m["put_result"], _json.dumps(summary).encode(), "application/json")
    print("TOTAL", summary["seconds"], "dtk", flush=True)


_main()
'''


def build_source(manifest_url: str) -> str:
    stage1 = (Path(__file__).with_name("stage1.py")).read_text(encoding="utf-8")
    return ("# Dibuat otomatis oleh personal-translator (pt.detect.kernel_runner). Jangan diedit di Kaggle.\n"
            + stage1 + RUNNER.replace(PLACEHOLDER, json.dumps(manifest_url)))
