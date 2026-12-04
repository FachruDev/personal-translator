"""LiveConn: koneksi yang diputus server saat diam (mis. selama permintaan GLM) diganti sebelum dipakai lagi."""

from __future__ import annotations

import psycopg

from pt import db


class _Conn:
    made = 0

    def __init__(self):
        _Conn.made += 1
        self.closed = False
        self.broken = False
        self.dead = False  # server sudah menutup koneksi; baru ketahuan saat dipakai
        self.info = type("I", (), {"transaction_status": 0})()

    def execute(self, sql, *a, **kw):
        if self.dead:
            self.broken = True
            raise psycopg.OperationalError("consuming input failed: server closed the connection unexpectedly")
        return sql

    def transaction(self):
        if self.dead:
            raise psycopg.OperationalError("server closed the connection unexpectedly")
        return "tx"

    def close(self):
        self.closed = True


def test_dead_connection_replaced_before_transaction_after_short_idle(monkeypatch):
    _Conn.made = 0
    monkeypatch.setattr(db, "connect", _Conn)
    t = [100.0]
    monkeypatch.setattr("time.monotonic", lambda: t[0])
    lc = db.LiveConn()
    lc.execute("SELECT 1")
    lc._c.dead = True          # Neon menutup koneksi selama permintaan GLM (±20 dtk)
    t[0] += 20
    assert lc.transaction() == "tx"  # diuji lebih dulu (SELECT 1) lalu diganti, transaksi tidak gagal
    assert _Conn.made == 2


def test_no_probe_when_used_again_quickly(monkeypatch):
    _Conn.made = 0
    monkeypatch.setattr(db, "connect", _Conn)
    t = [100.0]
    monkeypatch.setattr("time.monotonic", lambda: t[0])
    lc = db.LiveConn()
    lc.execute("SELECT 1")
    t[0] += 2
    calls = []
    lc._c.execute = lambda sql, *a, **kw: calls.append(sql)
    lc.transaction()
    assert calls == []  # baru dipakai 2 dtk lalu: tidak perlu SELECT 1
