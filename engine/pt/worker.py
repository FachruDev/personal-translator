"""Worker `pt worker` (docs/worker-design.md §3.5, §8).

Satu proses, satu thread per job dengan batas paralel per jenis. Detect berjalan berkelompok lewat batch GPU.
Poll adaptif: cepat saat ada pekerjaan, jarang saat kosong (compute Neon bisa tidur); `pt add` membangunkan
worker lewat berkas sinyal lokal. Hanya satu worker per PC (berkas kunci).
"""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import config, db, jobs
from .detect import batch as gpu
from .pipeline import collect_stage, context, publish_stage, translate_stage
from .storage import Storage

STAGES = {"collect": collect_stage.run, "translate": translate_stage.run, "publish": publish_stage.run}
LIMITS = {"collect": 1, "translate": 2, "publish": 2}


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def wake_file() -> Path:
    return config.settings().work_dir / "wake"


def wake() -> None:
    """Bangunkan worker yang sedang menunggu (dipanggil `pt add`)."""
    p = wake_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(time.time()), encoding="utf-8")


class WorkerLock:
    """Kunci berkas eksklusif; dilepas otomatis oleh OS bila proses mati."""

    def __init__(self):
        self.path = config.settings().work_dir / "worker.lock"
        self.fh = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+")
        try:
            if os.name == "nt":
                import msvcrt

                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            self.fh.close()
            self.fh = None
            return False


def run_job(st: Storage, job: dict, log) -> None:
    conn = db.LiveConn()
    label = str(job["chapter_id"])
    try:
        ctx = context.load(conn, job["chapter_id"])
        label = ctx.label
        log(f"{job['kind']} {label} mulai (percobaan {job['attempts']})")
        t0 = time.time()
        res = STAGES[job["kind"]](conn, st, ctx, job, log=lambda m: log(f"  [{label}] {m}"))
        jobs.complete(conn, job)
        log(f"{job['kind']} {label} selesai dalam {time.time() - t0:.0f} dtk {res}")
    except Exception as e:  # noqa: BLE001
        msg = config.redact(f"{type(e).__name__}: {e}")[:300]
        try:
            status = jobs.fail(conn, job, e)
            log(f"{job['kind']} {label} GAGAL -> {status}: {msg}")
        except Exception as e2:  # noqa: BLE001  (DB tidak bisa dihubungi) -> lease habis, job diulang otomatis
            log(f"{job['kind']} {label} GAGAL ({msg}); status tidak tercatat: {type(e2).__name__}")
    finally:
        conn.close()


class Worker:
    def __init__(self, once: bool = False, idle_poll: int = 600, active_poll: int = 5, batch_poll: int = 30,
                 policy: gpu.BatchPolicy | None = None, backend=None, log=None):
        self.once, self.idle_poll, self.active_poll, self.batch_poll = once, idle_poll, active_poll, batch_poll
        self.policy = policy or gpu.BatchPolicy()
        self._backend = backend
        self.log = log or (lambda m: print(f"{_ts()} {m}", flush=True))
        self.pool = ThreadPoolExecutor(sum(LIMITS.values()))
        self.running: dict[str, list[tuple[dict, Future]]] = {k: [] for k in LIMITS}
        self._last_batch_poll = 0.0
        self._stop = threading.Event()

    @property
    def backend(self):
        if self._backend is None:
            from .detect.kaggle_api import KaggleBackend

            self._backend = KaggleBackend()
        return self._backend

    # ------------------------------------------------------------------ langkah loop
    def _reap(self) -> None:
        for kind, items in self.running.items():
            self.running[kind] = [(j, f) for j, f in items if not f.done()]

    def _dispatch(self) -> None:
        for kind, limit in LIMITS.items():
            while len(self.running[kind]) < limit:
                job = jobs.claim(self.conn, [kind])
                if not job:
                    break
                self.running[kind].append((job, self.pool.submit(run_job, self.st, job, self.log)))

    def _batch_tick(self) -> bool:
        """Mengembalikan True bila ada batch GPU yang sedang berjalan."""
        b = gpu.running_batch(self.conn)
        if b:
            if time.time() - self._last_batch_poll >= self.batch_poll:
                self._last_batch_poll = time.time()
                try:
                    return gpu.poll(self.conn, self.st, self.backend, b, log=self.log) == "running"
                except Exception as e:  # noqa: BLE001  (jaringan/Kaggle sementara) -> coba lagi nanti
                    self.log(config.redact(f"batch: gagal memeriksa ({type(e).__name__}: {e})"[:300]))
            return True
        queued = gpu.queued_detect(self.conn)
        if gpu.should_start(queued, gpu.collecting_count(self.conn), self.policy):
            try:
                gpu.start(self.conn, self.st, self.backend, gpu.pick(queued, self.policy), log=self.log)
                self._last_batch_poll = time.time()
                return True
            except Exception as e:  # noqa: BLE001
                self.log(config.redact(f"batch: gagal dimulai ({type(e).__name__}: {e})"[:400]))
        return False

    def _heartbeat_loop(self) -> None:
        conn = db.LiveConn()
        try:
            while not self._stop.wait(60):
                ids = [j["id"] for items in self.running.values() for j, f in items if not f.done()]
                try:
                    jobs.heartbeat(conn, ids)
                except Exception:  # noqa: BLE001
                    conn.close()
                    conn = db.LiveConn()
        finally:
            conn.close()

    def _busy(self, batch_running: bool) -> bool:
        return batch_running or any(self.running.values()) or jobs.has_runnable(self.conn, list(jobs.KINDS))

    def _retry_soon(self, within_s: int = 1200) -> bool:
        """Mode --once: tetap tunggu bila ada percobaan ulang terjadwal dalam waktu dekat (bukan jeda kuota harian)."""
        nxt = jobs.next_run_after(self.conn)
        return nxt is not None and (nxt - datetime.now(timezone.utc)).total_seconds() <= within_s

    def _idle_sleep(self) -> None:
        wf = wake_file()
        seen = wf.stat().st_mtime if wf.exists() else 0
        nxt = jobs.next_run_after(self.conn)
        limit = self.idle_poll
        if nxt is not None:
            limit = max(self.active_poll, min(limit, (nxt - datetime.now(timezone.utc)).total_seconds() + 1))
        end = time.time() + limit
        while time.time() < end and not self._stop.is_set():
            time.sleep(1)
            if wf.exists() and wf.stat().st_mtime != seen:
                self.log("dibangunkan")
                return

    # ------------------------------------------------------------------ utama
    def run(self) -> int:
        lock = WorkerLock()
        if not lock.acquire():
            self.log("Worker lain sudah berjalan di PC ini.")
            return 3
        self.st = Storage.from_settings()
        self.conn = db.LiveConn()
        n = jobs.requeue_expired(self.conn)
        self.log(f"worker {jobs.WORKER_ID} mulai" + (f"; {n} job dengan lease habis diantrekan ulang" if n else ""))
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        try:
            while not self._stop.is_set():
                try:
                    self._reap()
                    self._dispatch()
                    batch_running = self._batch_tick()
                    busy = self._busy(batch_running)
                except Exception as e:  # noqa: BLE001  (koneksi DB putus, dsb.) -> sambung ulang
                    self.log(config.redact(f"loop: {type(e).__name__}: {e}")[:300])
                    self._reconnect()
                    busy = True
                if self.once and not busy and not self._retry_soon():
                    self.log("antrean kosong, selesai")
                    break
                if busy:
                    time.sleep(self.active_poll)
                else:
                    self._idle_sleep()
        except KeyboardInterrupt:
            self.log("dihentikan; job yang sedang berjalan akan diulang oleh worker berikutnya")
            self._release_own()
            return 130
        finally:
            self._stop.set()
            self.pool.shutdown(wait=False, cancel_futures=True)
        return 0

    def _reconnect(self) -> None:
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(self.active_poll)
        self.conn = db.LiveConn()

    def _release_own(self) -> None:
        try:
            self.conn.execute("""UPDATE jobs SET status = 'queued', locked_by = NULL, locked_until = NULL
                                 WHERE locked_by = %s AND status = 'running' AND kind <> 'detect'""",
                              (jobs.WORKER_ID,))
        except Exception:  # noqa: BLE001
            pass
