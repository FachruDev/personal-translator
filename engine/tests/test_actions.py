"""actions.add_urls: koneksi DB yang putus di tengah daftar link tidak menggagalkan link sisanya."""

from __future__ import annotations

import psycopg

from pt import actions


class _Conn:
    n = 0

    def __init__(self):
        _Conn.n += 1
        self.id = _Conn.n
        self.closed = False

    def close(self):
        self.closed = True


def test_add_urls_reconnects_after_connection_drop(monkeypatch):
    _Conn.n = 0
    monkeypatch.setattr(actions.db, "connect", _Conn)
    monkeypatch.setattr(actions, "wake", lambda: None)
    used: list[tuple[str, int]] = []

    def add_url(conn, url, series, chapter, force=False):
        if conn.closed:
            raise psycopg.OperationalError("the connection is closed")
        used.append((url, conn.id))
        if url == "u3" and conn.id == 1:  # koneksi pertama putus saat link ke-3
            conn.closed = True
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        return {"url": url, "chapter_id": None, "queued": True}

    monkeypatch.setattr(actions.intake, "add_url", add_url)
    res = actions.add_urls([f"u{i}" for i in range(1, 7)])
    assert [r.get("error") for r in res] == [None] * 6           # semua link tetap masuk
    assert used[:2] == [("u1", 1), ("u2", 1)] and ("u3", 2) in used  # u3 diulang dengan koneksi baru
    assert all(cid == 2 for u, cid in used[3:])


def test_add_urls_reports_error_when_reconnect_also_fails(monkeypatch):
    monkeypatch.setattr(actions.db, "connect", _Conn)
    monkeypatch.setattr(actions, "wake", lambda: None)

    def add_url(conn, url, series, chapter, force=False):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr(actions.intake, "add_url", add_url)
    res = actions.add_urls(["a", "b"])
    assert all("OperationalError" in r["error"] for r in res)
