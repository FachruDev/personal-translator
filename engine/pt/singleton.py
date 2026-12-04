"""Pengaman "satu worker saja" lewat heartbeat di database (lapis kedua selain WorkerLock berkas).

4 Des 2026: worker autostart (Task Scheduler, pythonw) dan worker yang dinyalakan dari MCP berjalan bersamaan dan
saling mengambil job; worker lama memakai kode lama sehingga collect ch 134 gagal berulang. Kunci berkas saja
ternyata bisa terlewati, jadi worker juga memeriksa tabel worker_heartbeat:
- saat mulai: ada worker lain yang heartbeat-nya segar dan prosesnya hidup -> worker ini tidak dijalankan;
- tiap heartbeat: bila tetap ada dua yang hidup, yang menyala BELAKANGAN mengalah (berhenti dengan rapi);
- saat berhenti dengan rapi: baris heartbeat dihapus agar restart berikutnya tidak tertahan.
Worker di PC yang sama dicek langsung lewat PID-nya (heartbeat sisa proses yang sudah mati diabaikan).
"""

from __future__ import annotations

import json
import os
import socket
from datetime import datetime, timezone

from . import jobs

FRESH_S = 150  # heartbeat ditulis tiap 60 dtk; lebih tua dari ini dianggap worker sudah mati


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def pid_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def is_live(worker_id: str, host: str | None = None, alive=pid_alive) -> bool:
    """Worker di PC ini: cek PID. Worker di PC lain: andalkan kesegaran heartbeat saja."""
    h, _, pid = worker_id.rpartition(":")
    if h == (host or socket.gethostname()) and pid.isdigit():
        return alive(int(pid))
    return True


def others(conn, me: str = jobs.WORKER_ID, alive=pid_alive) -> list[dict]:
    rows = conn.execute(
        "SELECT worker, seen_at, info FROM worker_heartbeat WHERE worker <> %s AND seen_at > now() - make_interval(secs => %s)",
        (me, FRESH_S)).fetchall()
    host = socket.gethostname()
    return [r for r in rows if is_live(r["worker"], host, alive)]


def _started(row: dict) -> str:
    info = row.get("info") or {}
    if isinstance(info, str):
        info = json.loads(info)
    return info.get("started") or ""


def should_yield(conn, my_started: str, me: str = jobs.WORKER_ID, alive=pid_alive) -> dict | None:
    """Worker lain yang hidup dan menyala lebih dulu (atau kode lama tanpa waktu mulai) -> worker ini mengalah."""
    for r in others(conn, me, alive):
        s = _started(r)
        if not s or s < my_started or (s == my_started and r["worker"] < me):
            return r
    return None


def beat(conn, started: str, version: str, me: str = jobs.WORKER_ID) -> None:
    conn.execute(
        """INSERT INTO worker_heartbeat (worker, info) VALUES (%s, %s::jsonb)
           ON CONFLICT (worker) DO UPDATE SET seen_at = now(), info = EXCLUDED.info""",
        (me, json.dumps({"version": version, "started": started})))


def forget(conn, me: str = jobs.WORKER_ID) -> None:
    conn.execute("DELETE FROM worker_heartbeat WHERE worker = %s", (me,))
