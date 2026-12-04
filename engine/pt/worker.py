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

from . import config, db, jobs, singleton
from .detect import batch as gpu
from .pipeline import collect_stage, context, publish_stage, request_stage, translate_stage
from .signals import stop_file, wake, wake_file  # noqa: F401  (diekspor ulang)
from .storage import Storage

STAGES = {"collect": collect_stage.run, "translate": translate_stage.run, "publish": publish_stage.run}
LIMITS = {"collect": 1, "translate": 5, "publish": 4, "request": 1}
# kunci engine.json dan batas atas yang diterima
CONFIG_LIMITS = {"translate": ("translate_workers", 10), "publish": ("publish_workers", 6)}
MAX_TRANSLATE_WORKERS = CONFIG_LIMITS["translate"][1]
POOL_SIZE = 32  # >= jumlah semua batas atas: batas bisa diubah di engine.json tanpa restart worker


def limits() -> dict[str, int]:
    """Job paralel per jenis (dibaca ulang tiap putaran loop, jadi perubahan engine.json langsung berlaku).
    Translate: 1 worker = 1 chapter ("translate_workers"); laju total GLM tetap dibatasi di translate/llm.py (pace).
    Publish: render & unggah, terutama CPU/jaringan PC ("publish_workers", bawaan 4).
    Collect: 1 worker = 1 chapter = 1 slot profil browser ("collect_workers", collect/profiles.py)."""
    from .collect.profiles import collect_workers

    out = dict(LIMITS)
    opts = config.engine_options()
    for kind, (key, top) in CONFIG_LIMITS.items():
        n = opts.get(key)
        if isinstance(n, int) and 1 <= n <= top:
            out[kind] = n
    out["collect"] = collect_workers()
    return out
REMOTE_WAKE_EVERY = 30  # detik: cek penanda bangun dari web (HEAD storage, tidak membangunkan Postgres)
BEAT_EVERY = 60         # detik: perbarui worker_heartbeat (hanya saat loop utama memang menyentuh DB)
REQUEUE_EVERY = 60      # detik: cek job dengan lease habis (lihat _requeue_tick)


def remote_wake_key(owner_id: str) -> str:
    """Objek kecil yang ditulis web saat membuat permintaan (desain web §6.2 no. 5)."""
    return f"{owner_id}/control/wake"


def _ts() -> str:
    return config.wib().strftime("%H:%M:%S")




def request_stop() -> bool:
    """Minta worker latar berhenti dengan rapi (job yang sedang jalan dikembalikan ke antrean)."""
    if not is_running():
        return False
    p = stop_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(time.time()), encoding="utf-8")
    for _ in range(30):
        time.sleep(1)
        if not is_running():
            return True
    return False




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

    def release(self) -> None:
        if not self.fh:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self.fh.close()
        self.fh = None


def log_file() -> Path:
    return config.data_dir() / "worker.log"


def is_running() -> bool:
    lock = WorkerLock()
    if lock.acquire():
        lock.release()
        return False
    return True


def start_background() -> dict:
    """Jalankan `pt worker` sebagai proses latar terpisah (tanpa jendela), log ke <data>/worker.log."""
    import subprocess
    import sys

    if is_running():
        return {"started": False, "running": True, "log": str(log_file())}
    lf = log_file()
    lf.parent.mkdir(parents=True, exist_ok=True)
    if lf.exists() and lf.stat().st_size > 5_000_000:
        lf.replace(lf.with_suffix(".log.1"))
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    cmd = [sys.executable, "-m", "pt.cli", "worker"]
    with open(lf, "a", encoding="utf-8") as out:
        kw = dict(stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, close_fds=True,
                  cwd=str(config.ROOT), env=env)
        try:
            # Keluar dari "job object" induk (mis. Claude desktop): tanpa ini Windows ikut mematikan worker saat
            # aplikasi induk ditutup (terjadi pada ch-18: worker mati di tengah translate).
            subprocess.Popen(cmd, creationflags=flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), **kw)
        except OSError:  # job object induk tidak mengizinkan breakaway -> tetap jalan, tapi ikut induk
            subprocess.Popen(cmd, creationflags=flags, **kw)
    for _ in range(20):  # tunggu sampai worker memegang kunci
        time.sleep(0.5)
        if is_running():
            return {"started": True, "running": True, "log": str(lf)}
    return {"started": True, "running": False, "log": str(lf), "note": "worker belum terlihat berjalan; cek log"}


def tail_log(lines: int = 40) -> list[str]:
    try:
        return log_file().read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    except FileNotFoundError:
        return []


def run_job(st: Storage, job: dict, log) -> None:
    conn = db.LiveConn()
    label = str(job["chapter_id"])
    try:
        if job["kind"] == "request":  # permintaan web: tanpa chapter
            label = f"request:{(job['payload'] or {}).get('action')}"
            log(f"{label} mulai (percobaan {job['attempts']})")
            t0 = time.time()
            res = request_stage.run(conn, st, job, log=lambda m: log(f"  [{label}] {m}"))
            jobs.complete(conn, job)
            log(f"{label} selesai dalam {time.time() - t0:.0f} dtk")
            return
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
        self._backends: dict = {}
        self.log = log or (lambda m: print(f"{_ts()} {m}", flush=True))
        self.limits = limits()
        self.pool = ThreadPoolExecutor(POOL_SIZE)
        self.running: dict[str, list[tuple[dict, Future]]] = {k: [] for k in self.limits}
        self._last_batch_poll = 0.0
        self._last_beat = 0.0
        self._last_requeue = time.time()  # saat mulai sudah dilakukan di run()
        self.started = singleton.now_iso()  # dibandingkan dengan worker lain (yang belakangan menyala mengalah)
        self._yield_to: str | None = None
        self._remote_key: str | None = None
        self._remote_seen = None
        self._stop = threading.Event()

    def backend_for(self, name: str | None = None):
        """Backend GPU: override (tes) > per nama batch > config/engine.json "gpu_backend"."""
        if self._backend is not None:
            return self._backend
        from .detect.backends import default_backend_name, get_backend

        name = name or default_backend_name()
        if name not in self._backends:
            self._backends[name] = get_backend(name)
        return self._backends[name]

    # ------------------------------------------------------------------ langkah loop
    def _reap(self) -> None:
        for kind, items in self.running.items():
            self.running[kind] = [(j, f) for j, f in items if not f.done()]

    def _requeue_tick(self) -> None:
        """Tiap menit: kembalikan job yang lease-nya habis (kecuali yang masih dikerjakan thread worker ini).
        Sebelumnya hanya saat worker mulai, sehingga job yang gagal saat internet putus menggantung sampai restart."""
        if time.time() - self._last_requeue < REQUEUE_EVERY:
            return
        self._last_requeue = time.time()
        mine = [j["id"] for items in self.running.values() for j, _ in items]
        n = jobs.requeue_expired(self.conn, exclude=mine)
        if n:
            self.log(f"{n} job dengan lease habis diantrekan ulang")

    def _dispatch(self) -> None:
        try:
            self.limits = limits()  # engine.json bisa diubah saat worker berjalan
        except Exception:  # noqa: BLE001  (berkas sedang ditulis/rusak: pakai batas terakhir)
            pass
        for kind, limit in self.limits.items():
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
                    return gpu.poll(self.conn, self.st, self.backend_for(b["backend"]), b, log=self.log) == "running"
                except Exception as e:  # noqa: BLE001  (jaringan/Kaggle sementara) -> coba lagi nanti
                    self.log(config.redact(f"batch: gagal memeriksa ({type(e).__name__}: {e})"[:300]))
            return True
        queued = gpu.queued_detect(self.conn)
        if gpu.should_start(queued, gpu.collecting_count(self.conn), self.policy):
            try:
                picked = gpu.pick(queued, self.policy)
                backend = self.backend_for(gpu.backend_name(picked[0]))
                gpu.start(self.conn, self.st, backend, picked, log=self.log)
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

    def _beat(self, force: bool = False) -> None:
        """Catat "worker hidup" untuk halaman pengelola web. Gagal (mis. tabel belum ada) tidak fatal."""
        if not force and time.time() - self._last_beat < BEAT_EVERY:
            return
        self._last_beat = time.time()
        try:
            singleton.beat(self.conn, self.started, __import__("pt").__version__)
            other = singleton.should_yield(self.conn, self.started)
            if other:  # dua worker hidup bersamaan: yang menyala belakangan (worker ini) mengalah
                self._yield_to = other["worker"]
        except Exception:  # noqa: BLE001
            pass

    def _remote_marker(self):
        if not self._remote_key:
            return None
        try:
            h = self.st.head(self._remote_key)
            return h.get("LastModified") if h else None
        except Exception:  # noqa: BLE001  (storage sementara tidak bisa dihubungi)
            return self._remote_seen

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
        next_remote = time.time() + REMOTE_WAKE_EVERY
        while time.time() < end and not self._stop.is_set():
            time.sleep(1)
            if stop_file().exists():
                return
            if wf.exists() and wf.stat().st_mtime != seen:
                self.log("dibangunkan")
                return
            if time.time() >= next_remote:
                next_remote = time.time() + REMOTE_WAKE_EVERY
                marker = self._remote_marker()
                if marker is not None and marker != self._remote_seen:
                    self._remote_seen = marker
                    self.log("dibangunkan dari web")
                    return

    # ------------------------------------------------------------------ utama
    def run(self) -> int:
        lock = WorkerLock()
        if not lock.acquire():
            self.log("Worker lain sudah berjalan di PC ini.")
            return 3
        stop_file().unlink(missing_ok=True)
        self.st = Storage.from_settings()
        self.conn = db.LiveConn()
        try:
            alive = singleton.others(self.conn)
        except Exception:  # noqa: BLE001  (tabel belum ada / DB sesaat tak terjangkau: andalkan kunci berkas)
            alive = []
        if alive:
            self.log(f"Worker lain masih hidup ({alive[0]['worker']}); worker ini tidak dijalankan.")
            self.conn.close()
            return 3
        n = jobs.requeue_expired(self.conn)
        try:
            self._remote_key = remote_wake_key(db.owner_id(self.conn))
            self._remote_seen = self._remote_marker()
        except Exception:  # noqa: BLE001
            self._remote_key = None
        try:  # notebook penjaga (mode semi): skrip terbaru + penunjuk batch aktif
            gpu.prepare_guard(self.conn, self.st, db.owner_id(self.conn))
        except Exception as e:  # noqa: BLE001
            self.log(config.redact(f"penjaga GPU belum siap: {type(e).__name__}: {e}"[:200]))
        self._beat(force=True)
        self.log(f"worker {jobs.WORKER_ID} mulai" + (f"; {n} job dengan lease habis diantrekan ulang" if n else ""))
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        try:
            while not self._stop.is_set():
                if stop_file().exists():
                    stop_file().unlink(missing_ok=True)
                    self.log("diminta berhenti; job yang sedang berjalan dikembalikan ke antrean")
                    self._release_own()
                    return 0
                if self._yield_to:
                    self.log(f"worker lain ({self._yield_to}) lebih dulu berjalan; worker ini berhenti, "
                             "job yang sedang berjalan dikembalikan ke antrean")
                    self._release_own()
                    return 0
                try:
                    self._reap()
                    self._requeue_tick()
                    self._dispatch()
                    batch_running = self._batch_tick()
                    busy = self._busy(batch_running)
                    self._beat()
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
            try:  # berhenti dengan rapi: hapus heartbeat agar worker berikutnya langsung boleh menyala
                singleton.forget(self.conn)
            except Exception:  # noqa: BLE001
                pass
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
