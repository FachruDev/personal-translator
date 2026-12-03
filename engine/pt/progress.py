"""Progres job yang sedang berjalan, disimpan di jobs.payload.progress (dibaca halaman Status web & tool status).

Bentuk (semua opsional kecuali phase/label):
  {"phase": "translate", "label": "Menerjemahkan", "done": 132, "total": 187, "unit": "area teks",
   "step": "permintaan 8/11", "retries": 2, "last_retry": "jawaban terpotong (reasoning)", "at": "<iso utc>"}

Penulisan dibatasi (MIN_INTERVAL) agar tidak membanjiri DB; perubahan fase dan percobaan ulang selalu ditulis.
Gagal menulis progres tidak menggagalkan job (progres hanya informasi).
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

MIN_INTERVAL = 3.0


def write(conn, job_id, state: dict) -> None:
    """Ganti jobs.payload.progress (dipakai juga oleh batch GPU untuk job detect)."""
    state = {**state, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    conn.execute("UPDATE jobs SET payload = jsonb_set(payload, '{progress}', %s::jsonb) WHERE id = %s",
                 (json.dumps(state, ensure_ascii=False), job_id))


class Progress:
    def __init__(self, conn, job_id, phase: str | None = None, label: str | None = None, **fields):
        self.conn, self.job_id = conn, job_id
        self.state: dict = {"retries": 0}
        self._last = 0.0
        if phase:
            self.set(phase, label, force=True, **fields)

    def set(self, phase: str | None = None, label: str | None = None, *, force: bool = False, **fields) -> None:
        if phase and phase != self.state.get("phase"):
            force = True
            for k in ("done", "total", "unit", "step"):  # angka fase sebelumnya tidak berlaku lagi
                self.state.pop(k, None)
        if phase:
            self.state["phase"] = phase
        if label:
            self.state["label"] = label
        self.state.update({k: v for k, v in fields.items() if v is not None})
        self._write(force)

    def retry(self, reason: str) -> None:
        self.state["retries"] = int(self.state.get("retries") or 0) + 1
        self.state["last_retry"] = reason[:160]
        self._write(True)

    def _write(self, force: bool) -> None:
        now = time.monotonic()
        if not force and now - self._last < MIN_INTERVAL:
            return
        self._last = now
        try:
            write(self.conn, self.job_id, self.state)
        except Exception:  # noqa: BLE001  (progres hanya informasi; error DB sungguhan muncul di langkah berikutnya)
            pass


def describe(running: dict | None, now: datetime | None = None) -> str | None:
    """Satu baris progres job berjalan (tool status). `running`: {kind, attempts, max, started, progress,
    last_error} dari status.chapter_rows. Format sama dengan web/lib/progress.ts."""
    if not running:
        return None
    p = running.get("progress") or {}
    parts = [p.get("label") or f"{running.get('kind')} berjalan"]
    done, total = p.get("done"), p.get("total")
    if isinstance(done, int) and isinstance(total, int) and total > 0:
        parts.append(f"{done}/{total} {p.get('unit') or ''}".rstrip() + f" ({round(100 * done / total)}%)")
    elif isinstance(done, int):
        parts.append(f"{done} {p.get('unit') or ''}".rstrip())
    if p.get("step"):
        parts.append(str(p["step"]))
    if p.get("retries"):
        parts.append(f"diulang {p['retries']}× (terakhir: {p.get('last_retry')})")
    attempts, max_attempts = running.get("attempts") or 1, running.get("max") or 5
    if attempts > 1:
        parts.append(f"percobaan {attempts}/{max_attempts}"
                     + (f" — sebelumnya: {str(running['last_error'])[:120]}" if running.get("last_error") else ""))
    started = running.get("started")
    if started:
        t0 = datetime.fromisoformat(str(started))
        mins = int(((now or datetime.now(timezone.utc)) - t0).total_seconds() // 60)
        parts.append(f"{mins} mnt berjalan")
    return " · ".join(parts)


class NullProgress(Progress):
    """Untuk pemanggilan tanpa job (tes, CLI lama)."""

    def __init__(self, *a, **kw):
        self.state = {"retries": 0}
        self._last = 0.0

    def _write(self, force: bool) -> None:
        pass
