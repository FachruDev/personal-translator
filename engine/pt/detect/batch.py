"""Batch GPU untuk tahap detect (docs/worker-design.md §4.2).

Banyak chapter dikirim dalam satu run kernel (sekali boot mesin). Hanya satu batch berjalan pada satu waktu
(satu kernel slug). Hasil per chapter dibaca dari storage begitu tersedia, jadi chapter yang selesai lebih dulu
bisa langsung lanjut ke translate selagi chapter lain di batch yang sama masih diproses.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .. import jobs
from ..storage import Storage
from .kernel_runner import build_source

PRESIGN_EXPIRES = 12 * 3600  # cukup untuk antre GPU + run; kernel lewat 2 jam dihentikan Kaggle
BATCH_TIMEOUT = timedelta(hours=3)


@dataclass
class BatchPolicy:
    wait_s: int = 300          # chapter tertua sudah menunggu selama ini -> berangkat
    max_pages: int = 1000      # atau halaman antre sudah sebanyak ini


def should_start(queued: list[dict], collecting: int, policy: BatchPolicy, now: datetime | None = None) -> bool:
    """queued: job detect antre [{created_at, pages}]; collecting: jumlah job collect yang masih queued/running."""
    if not queued:
        return False
    now = now or datetime.now(timezone.utc)
    oldest = min(q["created_at"] for q in queued)
    pages = sum(q["pages"] or 0 for q in queued)
    return collecting == 0 or (now - oldest).total_seconds() >= policy.wait_s or pages >= policy.max_pages


def pick(queued: list[dict], policy: BatchPolicy) -> list[dict]:
    """Ambil chapter urut terlama sampai batas halaman (minimal satu)."""
    out, pages = [], 0
    for q in sorted(queued, key=lambda q: q["created_at"]):
        if out and pages + (q["pages"] or 0) > policy.max_pages:
            break
        out.append(q)
        pages += q["pages"] or 0
    return out


def _prefix(owner_id, batch_id) -> str:
    return f"{owner_id}/batches/{batch_id}/"


def running_batch(conn) -> dict | None:
    return conn.execute("SELECT * FROM gpu_batches WHERE status IN ('preparing', 'running') "
                        "ORDER BY created_at LIMIT 1").fetchone()


def queued_detect(conn) -> list[dict]:
    return conn.execute(
        """SELECT j.*, (SELECT count(*) FROM pages p WHERE p.chapter_id = j.chapter_id) AS pages
           FROM jobs j WHERE j.kind = 'detect' AND j.status = 'queued' AND j.run_after <= now()
           ORDER BY j.created_at""").fetchall()


def collecting_count(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM jobs WHERE kind = 'collect' AND status IN ('queued', 'running')"
                        ).fetchone()["n"]


def build_manifest(conn, st: Storage, batch_id: str, owner_id: str, picked: list[dict]) -> dict:
    from ..pipeline import context

    chapters = []
    for j in picked:
        ctx = context.load(conn, j["chapter_id"])
        if not ctx.pages:
            raise jobs.PermanentError(f"{ctx.label}: belum ada halaman")
        chapters.append({
            "chapter_id": ctx.id,
            "pages": [{"idx": p["idx"], "name": f"{p['idx']:03d}{_ext(p['raw_key'])}",
                       "get": st.presign_get(p["raw_key"], PRESIGN_EXPIRES),
                       "put_clean": st.presign_put(ctx.key("clean", p["idx"]), PRESIGN_EXPIRES)} for p in ctx.pages],
            "put_det": st.presign_put(ctx.det_key, PRESIGN_EXPIRES),
            "put_result": st.presign_put(f"{_prefix(owner_id, batch_id)}result-{ctx.id}.json", PRESIGN_EXPIRES),
        })
    return {"batch_id": batch_id, "chapters": chapters,
            "put_result": st.presign_put(f"{_prefix(owner_id, batch_id)}result.json", PRESIGN_EXPIRES)}


def _ext(key: str) -> str:
    return "." + key.rsplit(".", 1)[-1] if "." in key.rsplit("/", 1)[-1] else ".webp"


def start(conn, st: Storage, backend, picked: list[dict], log=print) -> str:
    owner_id = str(picked[0]["owner_id"])
    with conn.transaction():
        batch_id = str(conn.execute(
            "INSERT INTO gpu_batches (owner_id, backend, page_count) VALUES (%s, %s, %s) RETURNING id",
            (owner_id, backend.name, sum(j["pages"] or 0 for j in picked))).fetchone()["id"])
        for j in picked:
            conn.execute("""UPDATE jobs SET status = 'running', batch_id = %s, attempts = attempts + 1,
                                   started_at = now(), locked_by = %s, locked_until = now() + %s
                            WHERE id = %s""", (batch_id, jobs.WORKER_ID, BATCH_TIMEOUT, j["id"]))
            jobs.set_chapter_status(conn, j["chapter_id"], "detecting")
    try:
        manifest = build_manifest(conn, st, batch_id, owner_id, picked)
        key = _prefix(owner_id, batch_id) + "manifest.json"
        st.put_bytes(key, json.dumps(manifest).encode(), "application/json")
        version = backend.push(build_source(st.presign_get(key, PRESIGN_EXPIRES)))
    except Exception as e:  # noqa: BLE001
        _fail_batch(conn, batch_id, e)
        raise
    with conn.transaction():
        conn.execute("UPDATE gpu_batches SET status = 'running', kernel_version = %s, started_at = now() "
                     "WHERE id = %s", (version, batch_id))
        jobs.event(conn, f"batch GPU dimulai: {len(picked)} chapter, {sum(j['pages'] or 0 for j in picked)} halaman, "
                         f"{backend.name} versi {version}", batch_id=batch_id)
        if hasattr(backend, "describe"):
            jobs.event(conn, backend.describe(), batch_id=batch_id, level="warn")
    log(f"batch {batch_id[:8]}: {len(picked)} chapter dikirim ke {backend.name} (versi {version})")
    if hasattr(backend, "describe"):
        log(backend.describe())
    return batch_id


def _fail_batch(conn, batch_id: str, exc: BaseException) -> None:
    """Batch gagal: semua job yang masih running di batch ini kembali ke antrean (atau gagal permanen)."""
    rows = conn.execute("SELECT * FROM jobs WHERE batch_id = %s AND status = 'running'", (batch_id,)).fetchall()
    for j in rows:
        jobs.fail(conn, j, exc)
    conn.execute("UPDATE gpu_batches SET status = 'failed', error = %s, finished_at = now() WHERE id = %s",
                 (jobs.config.redact(f"{type(exc).__name__}: {exc}")[:1500], batch_id))


def _read_json(st: Storage, key: str) -> dict | None:
    if st.head(key) is None:
        return None
    return json.loads(st.get_bytes(key))


def finish_chapter(conn, st: Storage, job: dict, res: dict) -> None:
    from ..pipeline import context

    if not res.get("ok"):
        jobs.fail(conn, job, RuntimeError(f"stage1 gagal di kernel: {res.get('error')}"))
        return
    ctx = context.load(conn, job["chapter_id"])
    with conn.transaction():
        with conn.cursor() as cur:
            cur.executemany("UPDATE pages SET clean_key = %s WHERE id = %s",
                            [(ctx.key("clean", p["idx"]), p["id"]) for p in ctx.pages])
    # kernel baru menimpa clean/ dengan nama yang sama -> cache lokal chapter sudah basi
    context.clear_work_dir(ctx)
    jobs.complete(conn, job)
    jobs.event(conn, f"detect: {res.get('pages')} halaman dalam {res.get('seconds')} dtk", job_id=job["id"],
               batch_id=job["batch_id"])


_LAST_STATUS: dict[str, str] = {}


def poll(conn, st: Storage, backend, batch: dict, log=print) -> str:
    """Periksa batch berjalan; selesaikan chapter yang hasilnya sudah ada. Mengembalikan status batch."""
    batch_id, owner_id = str(batch["id"]), str(batch["owner_id"])
    prefix = _prefix(owner_id, batch_id)
    pending = conn.execute("SELECT * FROM jobs WHERE batch_id = %s AND status = 'running'", (batch_id,)).fetchall()
    if not pending and not conn.execute("SELECT 1 FROM jobs WHERE batch_id = %s AND status = 'done' LIMIT 1",
                                        (batch_id,)).fetchone():
        # semua job di batch ini dibatalkan (mis. chapter dikumpulkan ulang): jangan tahan antrean deteksi
        # menunggu kernel yang hasilnya tidak dipakai lagi
        with conn.transaction():
            conn.execute("UPDATE gpu_batches SET status = 'cancelled', error = %s, finished_at = now() WHERE id = %s",
                         ("semua job batch dibatalkan", batch_id))
            jobs.event(conn, "batch GPU ditutup: semua chapter-nya dibatalkan", batch_id=batch_id, level="warn")
        log(f"batch {batch_id[:8]}: semua job dibatalkan -> ditutup")
        return "cancelled"
    for j in pending:
        res = _read_json(st, f"{prefix}result-{j['chapter_id']}.json")
        if res is not None:
            finish_chapter(conn, st, j, res)
    still = conn.execute("SELECT id FROM jobs WHERE batch_id = %s AND status = 'running'", (batch_id,)).fetchall()
    jobs.heartbeat(conn, [r["id"] for r in still], BATCH_TIMEOUT)

    summary = _read_json(st, prefix + "result.json")
    status, failure = backend.status()
    if _LAST_STATUS.get(batch_id) != status:
        _LAST_STATUS[batch_id] = status
        log(f"batch {batch_id[:8]}: kernel {status} {failure}".rstrip())
    age = datetime.now(timezone.utc) - (batch["started_at"] or batch["created_at"])
    # tepat setelah push, status bisa masih milik versi sebelumnya -> abaikan status akhir di menit pertama
    ended = status in ("complete", "error", "cancelled", "cancel_acknowledged") and age > timedelta(seconds=90)
    if summary is not None or ended or age > BATCH_TIMEOUT:
        if still:
            tail = backend.log_tail() if status != "complete" else ""
            _fail_batch(conn, batch_id, RuntimeError(
                f"kernel {status} {failure} tanpa hasil untuk {len(still)} chapter. Log: {tail[-800:]}"))
            log(f"batch {batch_id[:8]}: {status}, {len(still)} chapter tanpa hasil -> diulang")
            return "failed"
        gpu_s = (summary or {}).get("seconds")
        with conn.transaction():
            conn.execute("UPDATE gpu_batches SET status = 'done', gpu_seconds = %s, finished_at = now() WHERE id = %s",
                         (gpu_s, batch_id))
            conn.execute("INSERT INTO usage (owner_id, batch_id, provider, model, gpu_seconds, cost_usd) "
                         "VALUES (%s, %s, %s, 'stage1', %s, 0)", (owner_id, batch_id, backend.name, gpu_s))
            jobs.event(conn, f"batch GPU selesai dalam {gpu_s} dtk (kernel)", batch_id=batch_id)
        log(f"batch {batch_id[:8]}: selesai ({gpu_s} dtk di kernel)")
        return "done"
    return "running"
