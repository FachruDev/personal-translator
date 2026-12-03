"""Periksa gambar sebelum scan GPU: chapter ditahan setelah collect, halaman bisa dihapus & diberi nomor ulang."""

from __future__ import annotations

import pytest

from pt import config, jobs
from pt.pipeline import context
from pt.pipeline.review import review_pages
from tests.fakes import FakeStorage
from tests.test_queue import _mk_chapter, conn, schema  # noqa: F401  (fixture DB skema sementara)

pytestmark = pytest.mark.skipif(not config.env("DATABASE_URL"), reason="DATABASE_URL tidak ada")


def _pages(conn, cid, n, st):
    for i in range(1, n + 1):
        key = f"u/seri-uji/raw/{i:03d}.webp"
        st.put_bytes(key, b"x" * i)
        conn.execute("INSERT INTO pages (chapter_id, idx, raw_key, bytes) VALUES (%s, %s, %s, %s)", (cid, i, key, i))


def test_collect_holds_chapter_for_review(conn):  # noqa: F811
    owner, cid = _mk_chapter(conn, 31)
    context.set_option(conn, cid, "review", "on")
    jobs.enqueue(conn, owner, cid, "collect")
    job = jobs.claim(conn, ["collect"])
    assert job and str(job["chapter_id"]) == str(cid)
    assert jobs.complete(conn, job) is None  # tidak ada job detect
    ch = conn.execute("SELECT status FROM chapters WHERE id = %s", (cid,)).fetchone()
    assert ch["status"] == jobs.REVIEW_STATUS
    assert not conn.execute("SELECT 1 FROM jobs WHERE chapter_id = %s AND kind = 'detect'", (cid,)).fetchone()


def test_review_deletes_renumbers_and_proceeds(conn):  # noqa: F811
    st = FakeStorage()
    owner, cid = _mk_chapter(conn, 32)
    _pages(conn, cid, 4, st)
    jobs.set_chapter_status(conn, cid, jobs.REVIEW_STATUS)

    res = review_pages(conn, st, cid, [2, 4], proceed=True)
    assert res == {"deleted": 2, "pages": 2, "queued": True}
    rows = conn.execute("SELECT idx, raw_key FROM pages WHERE chapter_id = %s ORDER BY idx", (cid,)).fetchall()
    assert [(r["idx"], r["raw_key"]) for r in rows] == [(1, "u/seri-uji/raw/001.webp"), (2, "u/seri-uji/raw/003.webp")]
    assert sorted(st.objects) == ["u/seri-uji/raw/001.webp", "u/seri-uji/raw/003.webp"]
    ch = conn.execute("SELECT status, page_count FROM chapters WHERE id = %s", (cid,)).fetchone()
    assert (ch["status"], ch["page_count"]) == ("collected", 2)
    assert conn.execute("SELECT 1 FROM jobs WHERE chapter_id = %s AND kind = 'detect' AND status = 'queued'",
                        (cid,)).fetchone()


def test_review_guards(conn):  # noqa: F811
    st = FakeStorage()
    owner, cid = _mk_chapter(conn, 33)
    _pages(conn, cid, 2, st)
    with pytest.raises(jobs.PermanentError, match="tidak sedang menunggu"):
        review_pages(conn, st, cid, [1], proceed=False)
    jobs.set_chapter_status(conn, cid, jobs.REVIEW_STATUS)
    with pytest.raises(jobs.PermanentError, match="semua halaman"):
        review_pages(conn, st, cid, [1, 2], proceed=False)
    with pytest.raises(jobs.PermanentError, match="tidak ada di chapter"):
        review_pages(conn, st, cid, [9], proceed=False)
    assert len(st.objects) == 2  # tidak ada yang terhapus
