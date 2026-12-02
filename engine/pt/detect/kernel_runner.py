"""Kode yang berjalan DI kernel Kaggle/Colab (docs/worker-design.md §4.1).

Kernel script Kaggle hanya satu file, jadi `build_source()` menggabungkan stage1.py (apa adanya) + RUNNER di bawah.
Satu-satunya kredensial di dalam kode adalah satu URL presigned (berumur pendek) ke manifest batch; manifest
berisi URL presigned GET raw dan PUT clean/det/result per chapter. Tidak ada secret .env yang ikut terkirim.
"""

from __future__ import annotations

import json
from pathlib import Path

PLACEHOLDER = "__PT_MANIFEST_URL__"

RUNNER = r'''

# ============================================================================ runner (personal-translator)
import json as _json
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


def _main():
    t0 = _time.time()
    _sp.run([_sys.executable, "-m", "pip", "install", "-q", "transformers>=4.57"], check=False)
    m = _json.loads(_get(MANIFEST_URL))
    st = Stage1(log=lambda s: print(s, flush=True))
    print("batch", m["batch_id"], "device", st.device, "siap dalam", round(_time.time() - t0), "dtk", flush=True)
    work = Path("/kaggle/temp/pt") if Path("/kaggle").exists() else Path("/tmp/pt")
    summary = {"batch_id": m["batch_id"], "device": st.device, "setup_seconds": round(_time.time() - t0, 1),
               "chapters": []}
    for ch in m["chapters"]:
        res = {"chapter_id": ch["chapter_id"], "ok": False}
        t1 = _time.time()
        try:
            raw = work / ch["chapter_id"] / "raw"
            clean = work / ch["chapter_id"] / "clean"
            raw.mkdir(parents=True, exist_ok=True)
            with _Pool(8) as ex:
                blobs = list(ex.map(lambda p: _get(p["get"]), ch["pages"]))
            for p, b in zip(ch["pages"], blobs):
                (raw / p["name"]).write_bytes(b)
            det = st.process_chapter(raw, clean)

            def _up(p):
                return _put(p["put_clean"], (clean / (Path(p["name"]).stem + ".webp")).read_bytes(), "image/webp")

            with _Pool(8) as ex:
                list(ex.map(_up, ch["pages"]))
            _put(ch["put_det"], _json.dumps(det).encode(), "application/json")
            res.update(ok=True, pages=len(det), seconds=round(_time.time() - t1, 1))
        except Exception as e:
            _tb.print_exc()
            res["error"] = repr(e)[:500]
            res["seconds"] = round(_time.time() - t1, 1)
        print("chapter", ch["chapter_id"], res, flush=True)
        try:
            _put(ch["put_result"], _json.dumps(res).encode(), "application/json")
        except Exception:
            _tb.print_exc()
        summary["chapters"].append(res)
    summary["seconds"] = round(_time.time() - t0, 1)
    _put(m["put_result"], _json.dumps(summary).encode(), "application/json")
    print("TOTAL", summary["seconds"], "dtk", flush=True)


_main()
'''


def build_source(manifest_url: str) -> str:
    stage1 = (Path(__file__).with_name("stage1.py")).read_text(encoding="utf-8")
    return ("# Dibuat otomatis oleh personal-translator (pt.detect.kernel_runner). Jangan diedit di Kaggle.\n"
            + stage1 + RUNNER.replace(PLACEHOLDER, json.dumps(manifest_url)))
