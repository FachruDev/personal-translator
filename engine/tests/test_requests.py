"""Permintaan dari web (job `request`) dijalankan worker lewat pt.actions — di skema Postgres sementara."""

import io
import json
import zipfile

import pytest

from tests.test_queue import CH16, _mk_chapter, conn, schema  # noqa: F401  (fixture dipakai ulang)


def _enqueue_request(conn, payload: dict) -> str:
    from pt import db

    owner = db.owner_id(conn)
    return str(conn.execute("INSERT INTO jobs (owner_id, kind, payload) VALUES (%s, 'request', %s) RETURNING id",
                            (owner, json.dumps(payload))).fetchone()["id"])


def _job(conn, jid):
    return conn.execute("SELECT * FROM jobs WHERE id = %s", (jid,)).fetchone()


def test_request_validation(conn):
    from pt import jobs
    from pt.pipeline import request_stage

    for payload in ({"action": "hapus_semua"}, {"action": "add_urls", "urls": "bukan-list"},
                    {"action": "add_urls", "urls": ["https://x/chapter-1"] * 51},
                    {"action": "import_zip", "key": "orang-lain/uploads/a.zip", "series": "s", "chapter": "1"},
                    {"action": "import_zip", "key": "{o}/uploads/../x.zip", "series": "s", "chapter": "1"},
                    {"action": "retry", "chapter_id": "bukan-uuid"},
                    {"action": "add_urls", "urls": ["https://x/chapter-1"], "reasoning": "turbo"}):
        jid = _enqueue_request(conn, payload)
        with pytest.raises(jobs.PermanentError):
            request_stage.run(conn, None, _job(conn, jid), log=lambda m: None)
    conn.execute("DELETE FROM jobs")


def test_request_add_urls_and_retry(conn, monkeypatch):
    import socket

    from pt import db, jobs
    from pt.pipeline import request_stage

    # tanpa DNS sungguhan: domain uji di-resolve ke IP publik (pemeriksa SSRF tetap berjalan)
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(0, 0, 0, "", ("93.184.215.14", 443))]
                        if host == "example.com" else real(host, *a, **k))

    jid = _enqueue_request(conn, {"action": "add_urls", "reasoning": "low",
                                  "urls": ["https://example.com/manga/seri-web/chapter-3", "ftp://salah/chapter-1"]})
    res = request_stage.run(conn, None, _job(conn, jid), log=lambda m: None)
    assert res["accepted"] == 1 and "error" in res["items"][1]
    cid = res["items"][0]["chapter_id"]
    assert conn.execute("SELECT kind FROM jobs WHERE chapter_id = %s AND status = 'queued'", (cid,)).fetchone()["kind"] \
        == "collect"
    assert conn.execute("SELECT meta FROM chapters WHERE id = %s", (cid,)).fetchone()["meta"]["options"] == \
        {"reasoning": "low"}
    assert _job(conn, jid)["payload"]["result"]["accepted"] == 1  # hasil tersimpan untuk halaman pengelola

    jid2 = _enqueue_request(conn, {"action": "retry", "chapter_id": cid, "stage": "collect"})
    request_stage.run(conn, None, _job(conn, jid2), log=lambda m: None)
    assert conn.execute("SELECT count(*) AS n FROM jobs WHERE chapter_id = %s AND status = 'cancelled'",
                        (cid,)).fetchone()["n"] == 1
    conn.execute("DELETE FROM jobs")
    _ = db, jobs


@pytest.mark.skipif(not (CH16 / "det.json").exists(), reason="library lama tidak ada")
def test_import_zip_request_through_worker(conn, tmp_path, monkeypatch):
    """Web mengunggah zip ke storage + membuat job request -> worker: impor, deteksi, terjemah, terbit."""
    import requests

    from pt import db, worker
    from pt.detect.batch import BatchPolicy
    from pt.pipeline import stitch
    from tests.fakes import FakeBackend, FakeStorage

    monkeypatch.setattr(stitch, "enabled", lambda: False)  # FakeBackend mengembalikan halaman ch-16 lama apa adanya
    monkeypatch.setenv("PT_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setenv("NEON_AI_GATEWAY_BASE_URL", "https://gateway.invalid")
    monkeypatch.setenv("NEON_AI_GATEWAY_TOKEN", "test-token-not-real")
    cache = json.loads((CH16 / "glm_cache.json").read_text(encoding="utf-8"))

    class Resp:
        status_code = 200

        def __init__(self, d):
            self._d, self.text = d, json.dumps(d)

        def json(self):
            return self._d

    def post(url, headers=None, json=None, timeout=None):  # noqa: A002
        if "editor" in json["messages"][0]["content"]:
            return Resp({"choices": [{"message": {"content": "[]"}}], "usage": {}})
        ids = [p["text"][3:-1] for p in json["messages"][1]["content"] if p["type"] == "text" and p["text"].startswith("ID ")]
        arr = [{"id": i, "cat": cache[i]["cat"], "en": cache[i]["en"], "tr": cache[i]["tr"]} for i in ids]
        return Resp({"choices": [{"message": {"content": __import__("json").dumps(arr)}}], "usage": {}})

    monkeypatch.setattr(requests, "post", post)
    st = FakeStorage()
    monkeypatch.setattr(worker.Storage, "from_settings", classmethod(lambda cls: st))

    owner = db.owner_id(conn)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in (1, 2, 3):
            z.writestr(f"Page_{i}.webp", (CH16 / "raw" / f"{i:03d}.webp").read_bytes())
    key = f"{owner}/uploads/abc.zip"
    st.put_bytes(key, buf.getvalue())
    jid = _enqueue_request(conn, {"action": "import_zip", "key": key, "series": "Seri Zip Web", "chapter": "16",
                                  "site": "toonz.to"})

    w = worker.Worker(once=True, active_poll=0.2, batch_poll=0, backend=FakeBackend(st, CH16), log=lambda m: None,
                      policy=BatchPolicy(wait_s=0))
    assert w.run() == 0
    job = _job(conn, jid)
    assert job["status"] == "done", job["error"]
    ch = conn.execute("SELECT status, page_count FROM chapters WHERE id = %s",
                      (job["payload"]["result"]["chapter_id"],)).fetchone()
    assert (ch["status"], ch["page_count"]) == ("published", 3)
    assert st.head(key) is None  # zip unggahan dihapus setelah diimpor
    beat = conn.execute("SELECT seen_at FROM worker_heartbeat").fetchone()
    assert beat is not None


def test_remote_wake_marker(monkeypatch):
    from pt import worker
    from tests.fakes import FakeStorage

    st = FakeStorage()
    w = worker.Worker(once=True, log=lambda m: None)
    w.st = st
    w._remote_key = "o/control/wake"
    assert w._remote_marker() is None
    st.put_bytes("o/control/wake", b"1")
    st.objects_meta = {"o/control/wake": "t1"}
    assert w._remote_marker() == "t1"


def test_zip_bomb_limits(tmp_path, monkeypatch):
    from pt import jobs
    from pt.pipeline import intake

    monkeypatch.setattr(intake, "MAX_ZIP_ENTRIES", 3)
    z = tmp_path / "banyak.zip"
    with zipfile.ZipFile(z, "w") as f:
        for i in range(5):
            f.writestr(f"{i}.webp", b"x")
    with pytest.raises(jobs.PermanentError):
        intake._read_images(z)
    monkeypatch.setattr(intake, "MAX_ZIP_ENTRIES", 1000)
    monkeypatch.setattr(intake, "MAX_ZIP_TOTAL", 10_000)
    z2 = tmp_path / "besar.zip"
    with zipfile.ZipFile(z2, "w", compression=zipfile.ZIP_DEFLATED) as f:
        f.writestr("a.webp", b"\0" * 50_000)  # rasio kompresi sangat tinggi
    with pytest.raises(jobs.PermanentError):
        intake._read_images(z2)
