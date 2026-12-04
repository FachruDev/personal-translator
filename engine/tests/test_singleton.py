"""Pengaman satu worker lewat heartbeat DB (lapis kedua selain kunci berkas)."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys

from pt import singleton

HOST = socket.gethostname()


class _Conn:
    """Tabel worker_heartbeat tiruan: baris (worker, info) yang dianggap 'segar'."""

    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=None):
        me = params[0]
        rows = [{"worker": w, "seen_at": None, "info": info} for w, info in self.rows if w != me]
        return type("R", (), {"fetchall": lambda _self: rows})()


def test_pid_alive_detects_real_and_dead_processes():
    assert singleton.pid_alive(os.getpid())
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    assert not singleton.pid_alive(p.pid)


def test_others_ignores_dead_worker_on_this_pc():
    conn = _Conn([(f"{HOST}:111", {}), (f"{HOST}:222", {}), ("PC-LAIN:333", {})])
    alive = lambda pid: pid == 222  # noqa: E731
    got = [r["worker"] for r in singleton.others(conn, me=f"{HOST}:999", alive=alive)]
    assert got == [f"{HOST}:222", "PC-LAIN:333"]  # 111 sudah mati: heartbeat sisanya diabaikan


def test_later_worker_yields_to_earlier_one():
    early, late = "2026-12-04T07:59:36+00:00", "2026-12-04T08:47:48+00:00"
    conn = _Conn([(f"{HOST}:1", {"started": early}), (f"{HOST}:2", {"started": late})])
    alive = lambda pid: True  # noqa: E731
    assert singleton.should_yield(conn, late, me=f"{HOST}:2", alive=alive)["worker"] == f"{HOST}:1"
    assert singleton.should_yield(conn, early, me=f"{HOST}:1", alive=alive) is None  # yang lebih dulu tetap jalan


def test_worker_with_old_code_counts_as_earlier():
    """Worker kode lama tidak menulis waktu mulai dan tidak tahu harus mengalah: worker baru yang mengalah."""
    conn = _Conn([(f"{HOST}:1", json.dumps({"version": "0.1.0"}))])
    assert singleton.should_yield(conn, singleton.now_iso(), me=f"{HOST}:2", alive=lambda pid: True)
