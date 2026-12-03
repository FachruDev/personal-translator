"""Progres job untuk halaman Status: penulisan, format satu baris, laporan translate & percobaan ulang GLM."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import requests

from pt import progress
from pt.detect import batch as gpu
from pt.translate import glm, llm
from tests.fakes import FakeStorage


class _Conn:
    def __init__(self):
        self.writes: list[dict] = []

    def execute(self, sql, params=None):
        if "progress" in sql:
            self.writes.append(json.loads(params[0]))


def test_progress_throttles_but_always_writes_phase_and_retry(monkeypatch):
    conn = _Conn()
    p = progress.Progress(conn, "j1", "translate", "Menerjemahkan")
    p.set(done=1, total=10)          # dibatasi (terlalu cepat setelah tulisan pertama)
    p.retry("jawaban terpotong")     # selalu ditulis
    p.set("polish", "Koreksi")       # ganti fase: selalu ditulis, angka fase lama dibuang
    assert [w["phase"] for w in conn.writes] == ["translate", "translate", "polish"]
    assert conn.writes[1]["retries"] == 1 and conn.writes[1]["last_retry"] == "jawaban terpotong"
    assert "done" not in conn.writes[2] and conn.writes[2]["retries"] == 1


def test_describe_line():
    now = datetime(2026, 12, 3, 4, 10, tzinfo=timezone.utc)
    running = {"kind": "translate", "attempts": 2, "max": 5, "started": (now - timedelta(minutes=7)).isoformat(),
               "last_error": "ConnectionError: aborted",
               "progress": {"label": "Menerjemahkan (GLM)", "done": 132, "total": 187, "unit": "area teks",
                            "step": "permintaan 8/11", "retries": 2, "last_retry": "jawaban terpotong"}}
    line = progress.describe(running, now)
    assert line == ("Menerjemahkan (GLM) · 132/187 area teks (71%) · permintaan 8/11 · "
                    "diulang 2× (terakhir: jawaban terpotong) · percobaan 2/5 — sebelumnya: ConnectionError: aborted"
                    " · 7 mnt berjalan")
    assert progress.describe(None) is None


class _Resp:
    def __init__(self, d):
        self.status_code, self._d, self.text = 200, d, ""

    def json(self):
        return self._d


def test_translate_reports_progress_and_retries(monkeypatch):
    replies = iter([
        {"choices": [{"message": {"content": ""}, "finish_reason": "length"}], "usage": {}},  # terpotong
        None, None,
    ])

    def post(url, headers=None, json=None, timeout=None):  # noqa: A002
        r = next(replies)
        if r:
            return _Resp(r)
        ids = [p["text"][3:-1] for p in json["messages"][1]["content"]
               if p["type"] == "text" and p["text"].startswith("ID ")]
        arr = [{"id": i, "cat": "speech", "en": "hi", "tr": "hai"} for i in ids]
        return _Resp({"choices": [{"message": {"content": __import__("json").dumps(arr)}}], "usage": {}})

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(llm, "api_key", lambda p: "x")
    monkeypatch.setattr(llm, "endpoint", lambda p: "http://glm")
    monkeypatch.setattr(llm, "settings", lambda: {"provider": "neon", "glm_model": "glm-5-3-flash"})
    monkeypatch.setattr(llm, "crop_b64", lambda img, box: "")
    regions = {f"{p:03d}": [{"id": f"{p:03d}-{i}", "page": f"{p:03d}", "box": [0, 0, 1, 1]} for i in range(1, 16)]
               for p in (1, 2)}
    seen, retries = [], []
    n = glm.translate_chapter(["001", "002"], regions, lambda p: None, {}, {}, llm.Usage(), log=lambda m: None,
                              sleep=lambda s: None, on_progress=lambda *a: seen.append(a), on_retry=retries.append)
    assert n == 2
    assert seen == [(0, 2, 0, 30), (1, 2, 20, 30), (2, 2, 30, 30)]
    assert len(retries) == 1 and retries[0].startswith("jawaban terpotong")


def test_gpu_progress_from_kernel_file():
    st = FakeStorage()
    conn = _Conn()
    st.put_bytes("u1/batches/b1/progress-c1.json", json.dumps({"phase": "scan", "done": 40, "total": 84,
                                                               "device": "cuda:1"}).encode())
    still = [{"id": "j1", "chapter_id": "c1"}, {"id": "j2", "chapter_id": "c2"}]
    gpu.sync_progress(conn, st, "u1/batches/b1/", still, "running", manual=True, batch_id="b1")
    assert len(conn.writes) == 1  # c2 tanpa berkas progres di mode semi: tetap "menunggu kode dijalankan"
    w = conn.writes[0]
    assert (w["label"], w["done"], w["total"], w["step"]) == ("GPU: scan & hapus teks", 40, 84, "cuda:1")
    conn.writes.clear()
    gpu.sync_progress(conn, st, "u1/batches/b1/", still[1:], "queued", manual=False, batch_id="b1")
    assert conn.writes[0]["label"] == gpu.WAIT_AUTO
