"""Paralel: kernel memproses beberapa chapter bersamaan, batch per mode GPU, laju GLM bersama, zona waktu WIB."""

from __future__ import annotations

import io
import json
import sys
import threading
import time
import types
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from pt import config, worker
from pt.detect import batch as gpu
from pt.detect import kernel_runner
from pt.translate import llm
from tests.fakes import FakeStorage

# ------------------------------------------------------------------ kernel runner (dijalankan sungguhan, model palsu)

FAKE_STAGE1 = r'''
import threading as _th
import time as _t
from pathlib import Path
from PIL import Image


class Stage1:
    active = 0
    peak = 0
    lock = _th.Lock()

    def __init__(self, device=None, log=print):
        self.device = device or "cpu"

    def process_chapter(self, raw_dir, out_dir, log=None, on_page=None):
        cls = type(self)
        with cls.lock:
            cls.active += 1
            cls.peak = max(cls.peak, cls.active)
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            det = {}
            files = sorted(raw_dir.iterdir())
            for i, p in enumerate(files, 1):
                im = Image.open(p)
                im.save(out_dir / (p.stem + ".webp"), "WEBP")
                det[p.stem] = {"w": im.width, "h": im.height, "dets": []}
                if on_page:
                    on_page(i, len(files))
            _t.sleep(0.3)  # seolah GPU bekerja
            return det
        finally:
            with cls.lock:
                cls.active -= 1
'''


class _Store(BaseHTTPRequestHandler):
    objects: dict[str, bytes] = {}
    forbidden: set[str] = set()  # path yang menjawab 403 (URL presigned kedaluwarsa)

    def log_message(self, *a):  # senyap
        pass

    def do_GET(self):
        if self.path in self.forbidden:
            self.send_response(403)
            self.end_headers()
            return
        data = self.objects.get(self.path)
        self.send_response(200 if data is not None else 404)
        self.end_headers()
        if data is not None:
            self.wfile.write(data)

    def do_PUT(self):
        self.objects[self.path] = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.end_headers()


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 60), "white").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def store():
    _Store.objects = {}
    _Store.forbidden = set()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Store)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_kernel_runs_chapters_in_parallel(store, tmp_path, monkeypatch):
    _, base = store
    chapters = []
    for c in range(4):
        cid = f"ch{c}-0000-0000"
        pages = []
        for i in range(1, 3):
            _Store.objects[f"/raw/{cid}/{i:03d}.png"] = _png()
            pages.append({"idx": i, "name": f"{i:03d}.png", "get": f"{base}/raw/{cid}/{i:03d}.png",
                          "put_clean": f"{base}/clean/{cid}/{i:03d}.webp"})
        chapters.append({"chapter_id": cid, "pages": pages, "put_det": f"{base}/det/{cid}",
                         "put_result": f"{base}/result/{cid}", "put_progress": f"{base}/progress/{cid}"})
    _Store.objects["/manifest"] = json.dumps({"batch_id": "b1", "chapters": chapters, "workers": 3,
                                              "put_result": f"{base}/result"}).encode()

    monkeypatch.setenv("PT_RUNNER_NO_PIP", "1")
    monkeypatch.setenv("PT_RUNNER_WORK", str(tmp_path))
    fake_torch = types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False,
                                                                  device_count=lambda: 0))
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    source = FAKE_STAGE1 + kernel_runner.runner_body(f"{base}/manifest")
    ns: dict = {"__name__": "kernel"}
    t0 = time.time()
    exec(compile(source, "kernel", "exec"), ns)  # noqa: S102  (kode kernel buatan sendiri, model palsu)

    assert ns["Stage1"].peak == 3                       # 3 chapter sekaligus (workers=3)
    assert time.time() - t0 < 4 * 0.3 + 1               # lebih cepat dari 4 chapter berurutan + overhead
    for ch in chapters:
        res = json.loads(_Store.objects[f"/result/{ch['chapter_id']}"])
        assert res["ok"] and res["pages"] == 2
        assert f"/clean/{ch['chapter_id']}/001.webp" in _Store.objects
        assert json.loads(_Store.objects[f"/det/{ch['chapter_id']}"])["001"]["w"] == 40
        prog = json.loads(_Store.objects[f"/progress/{ch['chapter_id']}"])  # progres terakhir: unggah hasil
        assert prog["phase"] == "upload" and prog["done"] == prog["total"] == 2
    summary = json.loads(_Store.objects["/result"])
    assert summary["workers"] == 3 and len(summary["chapters"]) == 4


def test_guard_runs_new_batches_until_code_expires(store, tmp_path, monkeypatch):
    """Notebook penjaga: ambil batch dari penunjuk, lewati batch yang sudah dikerjakan, berhenti saat 403."""
    _, base = store

    def batch(bid, n):
        chs = []
        for c in range(n):
            cid = f"{bid}-ch{c}"
            _Store.objects[f"/raw/{cid}/001.png"] = _png()
            chs.append({"chapter_id": cid, "put_det": f"{base}/det/{cid}", "put_result": f"{base}/result/{cid}",
                        "pages": [{"idx": 1, "name": "001.png", "get": f"{base}/raw/{cid}/001.png",
                                   "put_clean": f"{base}/clean/{cid}/001.webp"}]})
        _Store.objects[f"/manifest/{bid}"] = json.dumps({"batch_id": bid, "chapters": chs, "workers": 2,
                                                         "put_result": f"{base}/summary/{bid}"}).encode()

    batch("b1", 2)
    batch("b2", 1)
    seen: list[str] = []

    class Ptr(_Store):
        def do_GET(self):
            if self.path == "/pointer":
                seen.append("x")
                if len(seen) <= 2:      # dua kali: batch b1 (yang kedua harus dilewati, sudah dikerjakan)
                    body = {"batch_id": "b1", "manifest": f"{base}/manifest/b1"}
                elif len(seen) == 3:    # lalu batch b2
                    body = {"batch_id": "b2", "manifest": f"{base}/manifest/b2"}
                elif len(seen) == 4:    # batch selesai: penunjuk dikosongkan
                    body = {"batch_id": None}
                else:                   # kode penjaga kedaluwarsa
                    self.send_response(403)
                    self.end_headers()
                    return
                data = json.dumps(body).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(data)
                return
            super().do_GET()

    store[0].RequestHandlerClass = Ptr
    monkeypatch.setenv("PT_RUNNER_NO_PIP", "1")
    monkeypatch.setenv("PT_RUNNER_WORK", str(tmp_path))
    monkeypatch.setenv("PT_GUARD_POLL", "0.05")
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(
        cuda=types.SimpleNamespace(is_available=lambda: False, device_count=lambda: 0)))
    ns: dict = {"__name__": "guard", "PT_POINTER": f"{base}/pointer"}
    exec(compile(FAKE_STAGE1 + kernel_runner.guard_body(), "guard", "exec"), ns)  # noqa: S102

    assert json.loads(_Store.objects["/summary/b1"])["chapters"][0]["ok"]
    assert len(json.loads(_Store.objects["/summary/b2"])["chapters"]) == 1
    for cid in ("b1-ch0", "b1-ch1", "b2-ch0"):
        assert json.loads(_Store.objects[f"/result/{cid}"])["ok"]
    assert len(seen) == 5  # berhenti sendiri setelah 403


def test_guard_code_and_pointer():
    st = FakeStorage()
    code = gpu.guard_code(st, "u1")
    assert code.startswith('PT_POINTER = "fake://get/u1/control/gpu-next.json"; import urllib.request as u; exec(')
    assert "u1/control/gpu-guard.py" in code
    gpu.set_pointer(st, "u1", "b9", "u1/batches/b9/manifest.json")
    assert json.loads(st.objects["u1/control/gpu-next.json"]) == {
        "batch_id": "b9", "manifest": "fake://get/u1/batches/b9/manifest.json"}
    gpu.set_pointer(st, "u1")
    assert json.loads(st.objects["u1/control/gpu-next.json"]) == {"batch_id": None, "manifest": None}
    gpu.publish_guard(st, "u1")
    src = st.objects["u1/control/gpu-guard.py"].decode()
    assert "_guard(PT_POINTER)" in src and "class Stage1" in src and "X-Amz" not in src  # tanpa URL/rahasia


# ------------------------------------------------------------------ batch per mode GPU + kode sementara

def _q(minutes: int, gpu_mode=None, pages=10):
    return {"created_at": datetime(2026, 12, 3, tzinfo=timezone.utc) + timedelta(minutes=minutes),
            "pages": pages, "gpu": gpu_mode}


def test_pick_keeps_one_backend_per_batch(monkeypatch):
    monkeypatch.setattr(config, "engine_options", lambda: {"gpu_backend": "kaggle"})
    queued = [_q(0, "semi"), _q(1, None), _q(2, "semi"), _q(3, "auto")]
    picked = gpu.pick(queued, gpu.BatchPolicy())
    assert [q["created_at"].minute for q in picked] == [0, 2]   # hanya semi; bawaan (kaggle) menunggu
    rest = [q for q in queued if q not in picked]
    assert [q["created_at"].minute for q in gpu.pick(rest, gpu.BatchPolicy())] == [1, 3]  # bawaan = auto


def test_manual_code_only_for_waiting_semi_batch():
    st = FakeStorage()
    now = datetime.now(timezone.utc)
    b = {"id": "b1", "owner_id": "u1", "backend": "colab", "status": "running", "created_at": now}
    code = gpu.manual_code(st, b)
    assert code.startswith("import urllib.request as u; exec(u.urlopen(")
    assert "u1/batches/b1/run.py" in code
    assert gpu.manual_code(st, {**b, "backend": "kaggle"}) is None
    assert gpu.manual_code(st, {**b, "status": "done"}) is None
    assert gpu.manual_code(st, {**b, "created_at": now - timedelta(hours=13)}) is None


# ------------------------------------------------------------------ translate paralel

def test_translate_workers_from_config(monkeypatch):
    monkeypatch.setattr(config, "engine_options", lambda: {})
    assert worker.limits()["translate"] == 5
    monkeypatch.setattr(config, "engine_options", lambda: {"translate_workers": 3})
    assert worker.limits()["translate"] == 3
    monkeypatch.setattr(config, "engine_options", lambda: {"translate_workers": 99})
    assert worker.limits()["translate"] == 5


def test_glm_pace_is_shared_between_threads(monkeypatch):
    monkeypatch.setattr(llm, "MIN_REQUEST_INTERVAL", 0.2)
    monkeypatch.setattr(llm, "_last_request", 0.0)
    starts: list[float] = []

    def call():
        llm.pace()
        starts.append(time.monotonic())

    threads = [threading.Thread(target=call) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    starts.sort()
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    assert all(g >= 0.18 for g in gaps)


# ------------------------------------------------------------------ WIB

def test_wib():
    utc = datetime(2026, 12, 3, 1, 48, tzinfo=timezone.utc)
    assert config.wib(utc).strftime("%d/%m %H:%M %Z") == "03/12 08:48 WIB"
    assert config.wib(datetime(2026, 12, 3, 17, 0)).strftime("%d/%m %H:%M") == "04/12 00:00"  # naive = UTC
