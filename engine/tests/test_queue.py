"""Tes integrasi antrean + pipeline di skema Postgres sementara (database Neon sungguhan, data produksi tidak
tersentuh). Storage, GPU, dan GLM memakai tiruan. Dilewati bila DATABASE_URL tidak ada.

Alur penuh: add --from (5 halaman ch-16) -> batch GPU tiruan -> translate (GLM tiruan) -> publish, semuanya lewat
`Worker(once=True)`; hasil `out/` dibandingkan per piksel dengan halaman id/ yang sudah terbit.
"""

import io
import json
import os
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PIL import Image

from pt import config

LEGACY_LIB = Path(os.environ.get("PT_LEGACY_LIB", r"G:\My Drive\personal-translator\library"))
CH16 = LEGACY_LIB / "the-secret-of-the-partner-next-to-you" / "ch-016"
pytestmark = pytest.mark.skipif(not config.env("DATABASE_URL"), reason="DATABASE_URL tidak ada")


def auth_substitution(name: str) -> dict:
    """Skema `auth` (migrasi 0003+) dipindah ke skema sementara juga — jangan pernah sentuh skema sungguhan."""
    return {"SCHEMA IF NOT EXISTS auth;": f"SCHEMA IF NOT EXISTS {name}_auth;", "auth.": f"{name}_auth."}


@pytest.fixture(scope="module")
def schema():
    import psycopg

    name = f"pt_test_{uuid.uuid4().hex[:10]}"
    direct = config.settings().database_url.replace("-pooler.", ".", 1)
    with psycopg.connect(direct, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {name}")
    old = os.environ.get("PT_DB_SCHEMA")
    os.environ["PT_DB_SCHEMA"] = name
    try:
        from pt import db

        db.migrate(log=lambda m: None, substitute=auth_substitution(name))
        with db.transaction() as conn:
            db.ensure_owner(conn, config.settings().owner_email)
        yield name
    finally:
        if old is None:
            os.environ.pop("PT_DB_SCHEMA", None)
        else:
            os.environ["PT_DB_SCHEMA"] = old
        with psycopg.connect(direct, autocommit=True) as c:
            c.execute(f"DROP SCHEMA IF EXISTS {name}_auth CASCADE")
            c.execute(f"DROP SCHEMA {name} CASCADE")


@pytest.fixture
def conn(schema):
    from pt import db

    c = db.connect()
    yield c
    c.close()


def _mk_chapter(conn, number):
    from pt import db
    from pt.pipeline.intake import find_or_create_series, upsert_chapter

    owner = db.owner_id(conn)
    sid = find_or_create_series(conn, owner, "seri-uji", "example.com", "seri-uji")
    cid, _ = upsert_chapter(conn, owner, sid, number, f"https://example.com/manga/seri-uji/chapter-{number}",
                            "example.com")
    return owner, cid


def test_schema_isolated(conn, schema):
    assert conn.execute("SELECT current_schema() AS s").fetchone()["s"] == schema
    # nama tabel tanpa skema harus menunjuk ke skema uji, bukan tabel produksi di public
    row = conn.execute("SELECT n.nspname AS s FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                       "WHERE c.oid = 'jobs'::regclass").fetchone()
    assert row["s"] == schema


def test_claim_skip_locked_and_lease(conn):
    from pt import db, jobs

    owner, c1 = _mk_chapter(conn, 1)
    _, c2 = _mk_chapter(conn, 2)
    j1 = jobs.enqueue(conn, owner, c1, "collect")
    assert jobs.enqueue(conn, owner, c1, "collect") is None  # satu job aktif per (chapter, kind)
    jobs.enqueue(conn, owner, c2, "collect")
    other = db.connect()
    try:
        a = jobs.claim(conn, ["collect"], worker="w1")
        b = jobs.claim(other, ["collect"], worker="w2")
        assert a and b and a["id"] != b["id"]
        assert jobs.claim(conn, ["collect"]) is None
        assert str(a["id"]) == j1
        st = conn.execute("SELECT status FROM chapters WHERE id = %s", (c1,)).fetchone()["status"]
        assert st == "collecting"
        conn.execute("UPDATE jobs SET locked_until = now() - interval '1 minute' WHERE id = %s", (a["id"],))
        assert jobs.requeue_expired(conn) == 1
        again = jobs.claim(conn, ["collect"], worker="w1")
        assert again["id"] == a["id"] and again["attempts"] == 2
    finally:
        other.close()
        conn.execute("DELETE FROM jobs")


def test_fail_classification(conn):
    from pt import jobs
    from pt.collect.browser import ChallengeError
    from pt.translate.llm import Blocked, QuotaExhausted

    owner, cid = _mk_chapter(conn, 3)
    for exc, job_status, ch_status in [
        (RuntimeError("timeout"), "queued", "queued"),
        (Blocked("HTTP 401"), "blocked", "blocked"),
        (ChallengeError("cf"), "needs_verification", "needs_verification"),
        (QuotaExhausted("kuota"), "queued", "paused"),
        (jobs.PermanentError("url"), "failed", "failed"),
    ]:
        jobs.enqueue(conn, owner, cid, "collect")
        job = jobs.claim(conn, ["collect"])
        jobs.fail(conn, job, exc)
        row = conn.execute("SELECT status, run_after FROM jobs WHERE id = %s", (job["id"],)).fetchone()
        ch = conn.execute("SELECT status, error FROM chapters WHERE id = %s", (cid,)).fetchone()
        assert (row["status"], ch["status"]) == (job_status, ch_status), type(exc).__name__
        if job_status == "queued":
            assert row["run_after"] > datetime.now(timezone.utc)
        conn.execute("UPDATE jobs SET status = 'cancelled' WHERE id = %s", (job["id"],))
    # retry habis -> failed
    jobs.enqueue(conn, owner, cid, "collect")
    conn.execute("UPDATE jobs SET attempts = max_attempts - 1 WHERE status = 'queued'")
    job = jobs.claim(conn, ["collect"])
    assert jobs.fail(conn, job, RuntimeError("lagi")) == "failed"
    conn.execute("DELETE FROM jobs")


def test_live_conn_reconnects(schema):
    """Neon memutus koneksi yang lama menganggur; LiveConn harus menyambung ulang tanpa error."""
    from pt import db

    lc = db.LiveConn(max_idle_s=0)
    try:
        assert lc.execute("SELECT 1 AS x").fetchone()["x"] == 1
        lc._c.close()                                   # koneksi diputus dari luar
        assert lc.execute("SELECT 2 AS x").fetchone()["x"] == 2
        pid = lc.execute("SELECT pg_backend_pid() AS p").fetchone()["p"]
        killer = db.connect()
        try:
            killer.execute("SELECT pg_terminate_backend(%s)", (pid,))  # server memutus sesi
        finally:
            killer.close()
        assert lc.execute("SELECT 3 AS x").fetchone()["x"] == 3
        # diputus server tepat sebelum dipakai, masih dalam batas max_idle_s (kasus monitor ch-18)
        lc2 = db.LiveConn(max_idle_s=3600)
        try:
            pid2 = lc2.execute("SELECT pg_backend_pid() AS p").fetchone()["p"]
            k2 = db.connect()
            try:
                k2.execute("SELECT pg_terminate_backend(%s)", (pid2,))
            finally:
                k2.close()
            assert lc2.execute("SELECT 5 AS x").fetchone()["x"] == 5
        finally:
            lc2.close()
        with lc.transaction():
            lc.execute("SELECT 4")
    finally:
        lc.close()


def test_glm_truncated_reasoning_grows_max_tokens():
    from pt.translate.llm import _grow_if_truncated

    body = {"max_tokens": 13200}
    assert _grow_if_truncated({"choices": [{"finish_reason": "length"}]}, body, lambda m: None, "koreksi")
    assert body["max_tokens"] == 26400
    assert not _grow_if_truncated({"choices": [{"finish_reason": "stop"}]}, body, lambda m: None, "koreksi")
    body["max_tokens"] = 64000
    assert not _grow_if_truncated({"choices": [{"finish_reason": "length"}]}, body, lambda m: None, "koreksi")


def test_batch_policy():
    from pt.detect.batch import BatchPolicy, pick, should_start

    now = datetime.now(timezone.utc)
    pol = BatchPolicy(wait_s=300, max_pages=100)
    q = [{"created_at": now - timedelta(seconds=10), "pages": 60}, {"created_at": now, "pages": 60}]
    assert not should_start([], 0, pol)
    assert should_start(q, 0, pol)                      # tidak ada lagi yang di-collect
    assert should_start(q, 2, pol)                      # 120 halaman >= batas
    assert not should_start(q[:1], 2, pol, now)         # masih ada collect, baru menunggu 10 dtk
    assert should_start(q[:1], 2, pol, now + timedelta(seconds=400))
    assert [x["pages"] for x in pick(q, pol)] == [60]   # batas halaman, minimal satu


@pytest.mark.skipif(not (CH16 / "det.json").exists(), reason="library lama tidak ada")
def test_full_pipeline_through_worker(conn, tmp_path, monkeypatch):
    import requests

    from pt import jobs, worker
    from pt.detect.batch import BatchPolicy
    from pt.pipeline import intake, stitch
    from tests.fakes import FakeBackend, FakeStorage

    # dibandingkan per piksel dengan halaman id/ lama -> halaman harus tetap seperti aslinya (tanpa jahit ulang)
    monkeypatch.setattr(stitch, "enabled", lambda: False)

    monkeypatch.setenv("PT_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setenv("NEON_AI_GATEWAY_BASE_URL", "https://gateway.invalid")
    monkeypatch.setenv("NEON_AI_GATEWAY_TOKEN", "test-token-not-real")
    legacy_cache = json.loads((CH16 / "glm_cache.json").read_text(encoding="utf-8"))

    calls = []

    class Resp:
        status_code = 200

        def __init__(self, d):
            self._d, self.text = d, json.dumps(d)

        def json(self):
            return self._d

    def post(url, headers=None, json=None, timeout=None):  # noqa: A002
        calls.append(json)
        if "editor" in json["messages"][0]["content"]:
            return Resp({"choices": [{"message": {"content": "[]"}}], "usage": {"prompt_tokens": 7, "completion_tokens": 1}})
        ids = [p["text"][3:-1] for p in json["messages"][1]["content"] if p["type"] == "text" and p["text"].startswith("ID ")]
        arr = [{"id": i, "cat": legacy_cache[i]["cat"], "en": legacy_cache[i]["en"], "tr": legacy_cache[i]["tr"]} for i in ids]
        return Resp({"choices": [{"message": {"content": __import__("json").dumps(arr)}}],
                     "usage": {"prompt_tokens": 1000, "completion_tokens": 500}})

    monkeypatch.setattr(requests, "post", post)

    src = tmp_path / "src"
    src.mkdir()
    for i in range(1, 6):
        shutil.copy(CH16 / "raw" / f"{i:03d}.webp", src / f"Page_{i}_x.webp")
    Image.new("RGB", (225, 300)).save(src / "Page_99_thumb.webp")  # gambar kecil -> dilewati

    st = FakeStorage()
    res = intake.add_local(conn, st, src, "Seri Lokal Uji", "16", title="Seri Lokal Uji", site="toonz.to",
                           log=lambda m: None)
    assert res["pages"] == 5 and res["skipped"] == ["Page_99_thumb.webp"]

    backend = FakeBackend(st, CH16)
    w = worker.Worker(once=True, active_poll=0.2, batch_poll=0, backend=backend, log=lambda m: None,
                      policy=BatchPolicy(wait_s=0))
    monkeypatch.setattr(worker.Storage, "from_settings", classmethod(lambda cls: st))
    assert w.run() == 0

    ch = conn.execute("SELECT * FROM chapters WHERE id = %s", (res["chapter_id"],)).fetchone()
    assert ch["status"] == "published", ch["error"]
    assert len(backend.pushes) == 1 and "class Stage1" in backend.pushes[0]
    pages = conn.execute("SELECT * FROM pages WHERE chapter_id = %s ORDER BY idx", (ch["id"],)).fetchall()
    assert [p["idx"] for p in pages] == [1, 2, 3, 4, 5] and all(p["out_key"] and p["clean_key"] for p in pages)
    # halaman terbit identik per piksel dengan id/ lama (terjemahan final yang sama, render yang sama)
    for p in pages:
        new = Image.open(io.BytesIO(st.get_bytes(p["out_key"]))).convert("RGB").tobytes()
        old = Image.open(CH16 / "id" / f"{p['idx']:03d}.webp").convert("RGB").tobytes()
        assert new == old, f"halaman {p['idx']}"
    kinds = [r["kind"] for r in conn.execute("SELECT kind FROM jobs WHERE chapter_id = %s AND status = 'done' "
                                              "ORDER BY created_at", (ch["id"],))]
    assert kinds == ["detect", "translate", "publish"]
    usage = conn.execute("SELECT provider, input_tokens, gpu_seconds FROM usage ORDER BY id").fetchall()
    assert any(u["provider"] == "fake" and u["gpu_seconds"] == 12.5 for u in usage)
    assert sum(u["input_tokens"] or 0 for u in usage) == sum(1000 if "ID " in json.dumps(c) else 7 for c in calls)

    # translate ulang: semua region sudah ada di DB -> tidak ada permintaan terjemah baru
    n_before = len(calls)
    jobs.retry_chapter(conn, ch["id"], ch["owner_id"], "translate")
    w2 = worker.Worker(once=True, active_poll=0.2, batch_poll=0, backend=backend, log=lambda m: None)
    assert w2.run() == 0
    assert len(calls) == n_before
    assert conn.execute("SELECT status FROM chapters WHERE id = %s", (ch["id"],)).fetchone()["status"] == "published"


def test_chapter_option_and_reset(conn):
    from pt.pipeline.context import load, reset_translations, set_option

    owner, cid = _mk_chapter(conn, 7)
    set_option(conn, cid, "reasoning", "low")
    assert load(conn, cid).option("reasoning") == "low"
    set_option(conn, cid, "reasoning", "medium")
    assert load(conn, cid).option("reasoning") == "medium"
    set_option(conn, cid, "reasoning", "default")
    assert load(conn, cid).option("reasoning") is None
    with pytest.raises(ValueError):
        set_option(conn, cid, "reasoning", "turbo")
    pid = conn.execute("INSERT INTO pages (chapter_id, idx, raw_key) VALUES (%s, 1, 'k') RETURNING id",
                       (cid,)).fetchone()["id"]
    conn.execute("""INSERT INTO regions (page_id, region_key, ord, bbox, label, category, translated_text, polished)
                    VALUES (%s, '1:text_bubble:0,0,1,1', 1, '{0,0,1,1}', 'text_bubble', 'speech', 'halo', true)""",
                 (pid,))
    assert reset_translations(conn, cid) == 1
    r = conn.execute("SELECT category, translated_text, polished, bbox FROM regions WHERE page_id = %s",
                     (pid,)).fetchone()
    assert r["category"] is None and r["translated_text"] is None and not r["polished"] and r["bbox"] == [0, 0, 1, 1]


def test_glossary_validation():
    from pt import actions

    for bad in ({"nama": []}, {"names": "Kiryong"}, {"translate": ["dialog"]}):
        with pytest.raises(ValueError):
            actions.glossary_set("seri-apa-saja", bad)


def test_apply_grants_skips_missing_role(tmp_path):
    """`pt db grants` hanya menerapkan berkas untuk role yang ada; role tak ada dilewati tanpa error."""
    from pt import db

    (tmp_path / "role_yang_tidak_ada_xyz.sql").write_text("SELECT 1;", encoding="utf-8")
    assert db.apply_grants(tmp_path) == []
