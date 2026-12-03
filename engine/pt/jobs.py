"""Antrean job di Neon Postgres (docs/worker-design.md §3).

- Klaim memakai `FOR UPDATE SKIP LOCKED` + lease (`locked_until`), diperpanjang heartbeat.
- Job yang lease-nya habis (PC mati/crash) dikembalikan ke antrean oleh `requeue_expired`.
- Error diklasifikasikan (§3.4): sementara -> retry dengan jeda, kuota -> paused, konfigurasi -> blocked,
  verifikasi anti-bot -> needs_verification, permanen -> failed.
- `chapters.status` adalah ringkasan untuk web; yang menggerakkan pekerjaan adalah tabel `jobs`.
"""

from __future__ import annotations

import json
import socket
import os
from datetime import datetime, timedelta, timezone

from . import config

CHAPTER_KINDS = ("collect", "detect", "translate", "publish")
KINDS = CHAPTER_KINDS + ("request",)  # request: permintaan dari web (tanpa chapter), dijalankan lewat pt.actions
NEXT_KIND = {"collect": "detect", "detect": "translate", "translate": "publish", "publish": None, "request": None}
RUNNING_STATUS = {"collect": "collecting", "detect": "detecting", "translate": "translating", "publish": "publishing"}
DONE_STATUS = {"collect": "collected", "detect": "detected", "translate": "translated", "publish": "published"}
ACTIVE = ("queued", "running")
REVIEW_STATUS = "needs_review"  # chapter ditahan setelah collect sampai pemilik memeriksa gambarnya
# Hasil job hanya dicatat bila job masih dipegang pemanggil (locked_by sama dengan saat diambil). Tanpa ini, thread
# worker lama yang masih berjalan setelah restart bisa menandai "queued"/"done" job yang sudah diambil worker baru.
_OWNED = "locked_by IS NOT DISTINCT FROM %s"
LEASE = timedelta(minutes=15)
BACKOFF_S = (60, 240, 900, 900, 900)

WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


class PermanentError(RuntimeError):
    """Kesalahan yang tidak akan hilang dengan mengulang (mis. URL tidak dikenali)."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def event(conn, message: str, *, job_id=None, batch_id=None, level: str = "info") -> None:
    conn.execute("INSERT INTO job_events (job_id, batch_id, level, message) VALUES (%s, %s, %s, %s)",
                 (job_id, batch_id, level, config.redact(message)[:2000]))


def set_chapter_status(conn, chapter_id, status: str, error: str | None = None, **extra) -> None:
    sets, params = ["status = %s", "error = %s", "updated_at = now()"], [status, error]
    if status == "published":
        sets.append("published_at = now()")
    for k, v in extra.items():
        if k not in ("page_count", "title", "source_site"):
            raise ValueError(k)
        sets.append(f"{k} = %s")
        params.append(v)
    conn.execute(f"UPDATE chapters SET {', '.join(sets)} WHERE id = %s", (*params, chapter_id))


def enqueue(conn, owner_id, chapter_id, kind: str, payload: dict | None = None, priority: int = 0,
            run_after: datetime | None = None) -> str | None:
    """Buat job baru kecuali chapter sudah punya job aktif dengan jenis yang sama (indeks jobs_one_active)."""
    if kind not in KINDS:
        raise ValueError(kind)
    row = conn.execute(
        """INSERT INTO jobs (owner_id, chapter_id, kind, payload, priority, run_after)
           VALUES (%s, %s, %s, %s, %s, coalesce(%s, now()))
           ON CONFLICT (chapter_id, kind) WHERE status IN ('queued', 'running') DO NOTHING
           RETURNING id""",
        (owner_id, chapter_id, kind, json.dumps(payload or {}), priority, run_after)).fetchone()
    return str(row["id"]) if row else None


def claim(conn, kinds: tuple[str, ...] | list[str], worker: str = WORKER_ID) -> dict | None:
    with conn.transaction():
        row = conn.execute(
            """UPDATE jobs SET status = 'running', attempts = attempts + 1, locked_by = %s,
                      locked_until = now() + %s, started_at = now(), error = NULL,
                      -- progres percobaan sebelumnya dibuang; error-nya disimpan agar tetap terlihat di Status
                      payload = (payload - 'progress') || CASE WHEN error IS NULL THEN '{}'::jsonb
                                ELSE jsonb_build_object('last_error', left(error, 300)) END
               WHERE id = (SELECT id FROM jobs
                           WHERE status = 'queued' AND kind = ANY(%s) AND run_after <= now()
                           ORDER BY priority DESC, created_at
                           FOR UPDATE SKIP LOCKED LIMIT 1)
               RETURNING *""", (worker, LEASE, list(kinds))).fetchone()
        if row and row["chapter_id"]:
            set_chapter_status(conn, row["chapter_id"], RUNNING_STATUS[row["kind"]])
    return row


def heartbeat(conn, job_ids: list, lease: timedelta = LEASE) -> None:
    if job_ids:
        conn.execute("UPDATE jobs SET locked_until = now() + %s WHERE id = ANY(%s) AND status = 'running'",
                     (lease, list(job_ids)))


def complete(conn, job: dict, next_payload: dict | None = None) -> str | None:
    """Tandai selesai, perbarui status chapter, dan antrekan tahap berikutnya. Mengembalikan id job berikutnya.
    Hanya berlaku bila job masih dipegang pemanggil (lihat _OWNED)."""
    with conn.transaction():
        if not conn.execute("UPDATE jobs SET status = 'done', finished_at = now(), locked_until = NULL "
                            f"WHERE id = %s AND {_OWNED} RETURNING id", (job["id"], job.get("locked_by"))).fetchone():
            return None
        if job["chapter_id"]:
            set_chapter_status(conn, job["chapter_id"], DONE_STATUS[job["kind"]])
        nxt = NEXT_KIND[job["kind"]]
        if nxt == "detect" and job["chapter_id"]:
            from .pipeline.context import wants_review

            if wants_review(conn, job["chapter_id"]):  # pemilik ingin memeriksa gambar dulu sebelum scan GPU
                set_chapter_status(conn, job["chapter_id"], REVIEW_STATUS)
                event(conn, "gambar terambil: menunggu diperiksa pemilik sebelum scan GPU", job_id=job["id"])
                return None
        return enqueue(conn, job["owner_id"], job["chapter_id"], nxt, next_payload) if nxt else None


def classify(exc: BaseException, attempts: int, max_attempts: int) -> tuple[str, datetime | None]:
    """(status job, run_after) untuk sebuah error. Status 'queued' berarti diulang setelah run_after."""
    from .collect.browser import ChallengeError
    from .translate.llm import Blocked, QuotaExhausted

    if isinstance(exc, ChallengeError):
        return "needs_verification", None
    if isinstance(exc, Blocked):
        return "blocked", None
    if isinstance(exc, QuotaExhausted):
        tomorrow = (_now() + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
        return "paused", tomorrow
    if isinstance(exc, (PermanentError, ValueError)) or attempts >= max_attempts:
        return "failed", None
    return "queued", _now() + timedelta(seconds=BACKOFF_S[min(attempts, len(BACKOFF_S)) - 1])


CHAPTER_STATUS_FOR = {"needs_verification": "needs_verification", "blocked": "blocked", "paused": "paused",
                      "failed": "failed"}


def fail(conn, job: dict, exc: BaseException) -> str:
    """Catat kegagalan job sesuai klasifikasi. Mengembalikan status job yang baru."""
    msg = config.redact(f"{type(exc).__name__}: {exc}")[:1500]
    status, run_after = classify(exc, job["attempts"], job["max_attempts"])
    with conn.transaction():
        if status in ("queued", "paused"):
            row = conn.execute(f"""UPDATE jobs SET status = 'queued', error = %s, run_after = %s, locked_by = NULL,
                                          locked_until = NULL, batch_id = NULL WHERE id = %s AND {_OWNED}
                                   RETURNING id""", (msg, run_after, job["id"], job.get("locked_by"))).fetchone()
        else:
            row = conn.execute(f"""UPDATE jobs SET status = %s, error = %s, finished_at = now(), locked_until = NULL
                                   WHERE id = %s AND {_OWNED} RETURNING id""",
                               (status, msg, job["id"], job.get("locked_by"))).fetchone()
        if not row:  # job sudah dilepas/diambil worker lain (mis. thread worker lama setelah restart): jangan ubah
            return "stale"
        if job["chapter_id"]:
            chapter_status = CHAPTER_STATUS_FOR.get(status) or ("queued" if job["kind"] == "collect"
                                                                else DONE_STATUS[_prev(job["kind"])])
            set_chapter_status(conn, job["chapter_id"], chapter_status, msg)
        event(conn, f"{job['kind']} gagal (percobaan {job['attempts']}): {msg} -> {status}",
              job_id=job["id"], level="error")
    return "paused" if status == "paused" else status


def _prev(kind: str) -> str:
    return {"detect": "collect", "translate": "detect", "publish": "translate"}[kind]


def requeue_expired(conn, exclude: list | None = None) -> int:
    """Job 'running' yang lease-nya lewat dikembalikan ke antrean: worker mati, atau kegagalannya tidak sempat
    dicatat (mis. internet putus: "status tidak tercatat"). `exclude`: job yang masih dikerjakan thread worker ini
    (lease-nya bisa lewat saat DB tidak terjangkau, tapi pekerjaannya belum selesai)."""
    rows = conn.execute(
        """UPDATE jobs SET status = 'queued', locked_by = NULL, locked_until = NULL, batch_id = NULL,
                  error = coalesce(error, '') || ' [lease habis, diulang]'
           WHERE status = 'running' AND locked_until < now() AND NOT (id::text = ANY(%s))
           RETURNING id, chapter_id, kind""", ([str(i) for i in (exclude or [])],)).fetchall()
    for r in rows:
        event(conn, f"{r['kind']}: lease habis, dikembalikan ke antrean", job_id=r["id"], level="warn")
    return len(rows)


def retry_chapter(conn, chapter_id, owner_id, from_kind: str) -> str | None:
    """Batalkan job aktif chapter lalu antrekan ulang mulai dari tahap `from_kind`."""
    if from_kind not in CHAPTER_KINDS:
        raise ValueError(from_kind)
    with conn.transaction():
        conn.execute("""UPDATE jobs SET status = 'cancelled', finished_at = now(), locked_until = NULL
                        WHERE chapter_id = %s AND status IN ('queued', 'running', 'paused', 'blocked',
                                                             'needs_verification', 'failed')""", (chapter_id,))
        set_chapter_status(conn, chapter_id, "queued" if from_kind == "collect" else DONE_STATUS[_prev(from_kind)])
        return enqueue(conn, owner_id, chapter_id, from_kind, priority=1)


def queue_summary(conn) -> dict:
    rows = conn.execute("""SELECT kind, status, count(*) AS n FROM jobs
                           WHERE status IN ('queued', 'running') GROUP BY kind, status""").fetchall()
    return {f"{r['kind']}:{r['status']}": r["n"] for r in rows}


def has_runnable(conn, kinds) -> bool:
    return bool(conn.execute("""SELECT 1 FROM jobs WHERE status = 'queued' AND kind = ANY(%s)
                                AND run_after <= now() LIMIT 1""", (list(kinds),)).fetchone())


def next_run_after(conn) -> datetime | None:
    row = conn.execute("SELECT min(run_after) AS t FROM jobs WHERE status = 'queued'").fetchone()
    return row["t"] if row else None
