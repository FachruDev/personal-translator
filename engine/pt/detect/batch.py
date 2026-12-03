"""Batch GPU untuk tahap detect (docs/worker-design.md §4.2).

Banyak chapter dikirim dalam satu run kernel (sekali boot mesin). Hanya satu batch berjalan pada satu waktu
(satu kernel slug). Hasil per chapter dibaca dari storage begitu tersedia, jadi chapter yang selesai lebih dulu
bisa langsung lanjut ke translate selagi chapter lain di batch yang sama masih diproses.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .. import config, jobs, progress
from ..storage import Storage
from .backends import is_manual, name_for_mode
from .kernel_runner import build_guard_source, build_source

PRESIGN_EXPIRES = 12 * 3600  # cukup untuk antre GPU + run; kernel lewat 2 jam dihentikan Kaggle
BATCH_TIMEOUT = timedelta(hours=3)
DEFAULT_CHAPTER_WORKERS = 5  # chapter yang diproses bersamaan di kernel (engine.json "gpu_chapter_workers")
WAIT_SEMI = "Menunggu kode semi-manual dijalankan di notebook"
WAIT_AUTO = "Dikirim ke Kaggle, menunggu antrean GPU"
KERNEL_LABEL = {"queued": WAIT_AUTO, "running": "Kernel Kaggle berjalan (menyiapkan model)"}
PHASE_LABEL = {"download": "GPU: mengunduh halaman", "scan": "GPU: scan & hapus teks",
               "upload": "GPU: mengunggah hasil", "wait": "GPU: menunggu giliran (chapter lain sedang diproses)"}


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
    """Ambil chapter urut terlama sampai batas halaman (minimal satu). Satu batch = satu backend: hanya chapter
    dengan mode GPU (auto/semi) yang sama dengan chapter tertua; sisanya menunggu batch berikutnya."""
    ordered = sorted(queued, key=lambda q: q["created_at"])
    backend = backend_name(ordered[0]) if ordered else None
    out, pages = [], 0
    for q in ordered:
        if backend_name(q) != backend:
            continue
        if out and pages + (q["pages"] or 0) > policy.max_pages:
            break
        out.append(q)
        pages += q["pages"] or 0
    return out


def backend_name(job: dict) -> str:
    """Backend untuk job detect: opsi chapter `gpu` (kolom hasil queued_detect) atau bawaan engine.json."""
    return name_for_mode(job.get("gpu"))


def chapter_workers() -> int:
    n = config.engine_options().get("gpu_chapter_workers")
    return n if isinstance(n, int) and 1 <= n <= 16 else DEFAULT_CHAPTER_WORKERS


def _prefix(owner_id, batch_id) -> str:
    return f"{owner_id}/batches/{batch_id}/"


def script_key(owner_id, batch_id) -> str:
    """Skrip kernel batch mode semi (sama persis dengan yang di-push ke Kaggle pada mode auto)."""
    return _prefix(owner_id, batch_id) + "run.py"


# ------------------------------------------------------------------ notebook penjaga (mode semi)
def guard_key(owner_id) -> str:
    """Skrip notebook penjaga: tanpa URL/rahasia, sama untuk semua sesi (diunggah ulang saat worker mulai)."""
    return f"{owner_id}/control/gpu-guard.py"


def pointer_key(owner_id) -> str:
    """Penunjuk batch semi yang sedang menunggu: {"batch_id", "manifest": URL presigned} atau {"batch_id": null}."""
    return f"{owner_id}/control/gpu-next.json"


def publish_guard(st: Storage, owner_id) -> None:
    st.put_bytes(guard_key(owner_id), build_guard_source().encode("utf-8"), "text/x-python")


def set_pointer(st: Storage, owner_id, batch_id: str | None = None, manifest_key: str | None = None) -> None:
    body = {"batch_id": batch_id,
            "manifest": st.presign_get(manifest_key, PRESIGN_EXPIRES) if batch_id and manifest_key else None}
    st.put_bytes(pointer_key(owner_id), json.dumps(body).encode(), "application/json")


def prepare_guard(conn, st: Storage, owner_id) -> None:
    """Saat worker mulai: unggah skrip penjaga terbaru dan samakan penunjuk dengan batch semi yang sedang aktif."""
    publish_guard(st, owner_id)
    b = running_batch(conn)
    if b and is_manual(b["backend"]):
        set_pointer(st, owner_id, str(b["id"]), _prefix(owner_id, b["id"]) + "manifest.json")
    else:
        set_pointer(st, owner_id)


def guard_code(st: Storage, owner_id) -> str:
    """Satu baris kode notebook penjaga (berlaku 12 jam): unduh skrip penjaga lalu jalankan terus; setiap batch
    semi baru diambil otomatis lewat penunjuk. Dibuat saat diminta, tidak disimpan."""
    ptr = st.presign_get(pointer_key(owner_id), PRESIGN_EXPIRES)
    src = st.presign_get(guard_key(owner_id), PRESIGN_EXPIRES)
    return f'PT_POINTER = "{ptr}"; import urllib.request as u; exec(u.urlopen("{src}").read().decode("utf-8"))'


def manual_code(st: Storage, batch: dict) -> str | None:
    """Satu baris kode sementara untuk sel notebook Kaggle/Colab: unduh skrip batch lalu jalankan.

    URL presigned dibuat saat diminta (tidak disimpan di DB) dan berlaku sampai URL di dalam skrip kedaluwarsa
    (12 jam sejak batch dibuat). None bila batch bukan mode semi, sudah selesai, atau sudah kedaluwarsa."""
    if not is_manual(batch["backend"]) or batch["status"] not in ("preparing", "running"):
        return None
    left = PRESIGN_EXPIRES - (datetime.now(timezone.utc) - batch["created_at"]).total_seconds()
    if left < 60:
        return None
    url = st.presign_get(script_key(batch["owner_id"], batch["id"]), int(left))
    return f'import urllib.request as u; exec(u.urlopen("{url}").read().decode("utf-8"))'


def running_batch(conn) -> dict | None:
    return conn.execute("SELECT * FROM gpu_batches WHERE status IN ('preparing', 'running') "
                        "ORDER BY created_at LIMIT 1").fetchone()


def queued_detect(conn) -> list[dict]:
    return conn.execute(
        """SELECT j.*, (SELECT count(*) FROM pages p WHERE p.chapter_id = j.chapter_id) AS pages,
                  (SELECT c.meta->'options'->>'gpu' FROM chapters c WHERE c.id = j.chapter_id) AS gpu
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
            "put_progress": st.presign_put(f"{_prefix(owner_id, batch_id)}progress-{ctx.id}.json", PRESIGN_EXPIRES),
        })
    return {"batch_id": batch_id, "chapters": chapters, "workers": chapter_workers(),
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
        source = build_source(st.presign_get(key, PRESIGN_EXPIRES))
        if is_manual(backend.name):  # mode semi: kode sementara per batch (manual_code) atau notebook penjaga
            st.put_bytes(script_key(owner_id, batch_id), source.encode("utf-8"), "text/x-python")
            set_pointer(st, owner_id, batch_id, key)
        version = backend.push(source)
    except Exception as e:  # noqa: BLE001
        _fail_batch(conn, batch_id, e)
        raise
    wait = WAIT_SEMI if is_manual(backend.name) else WAIT_AUTO
    for j in picked:
        progress.write(conn, j["id"], {"phase": "gpu_wait", "label": wait, "batch": batch_id[:8]})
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


def sync_progress(conn, st: Storage, prefix: str, still: list[dict], kernel_status: str, manual: bool,
                  batch_id: str) -> None:
    """Salin progres per chapter yang ditulis kernel (progress-<chapter>.json) ke jobs.payload.progress.
    Tanpa berkas progres: mode semi = kode belum dijalankan; mode auto = status kernel dari Kaggle API."""
    for r in still:
        try:
            p = _read_json(st, f"{prefix}progress-{r['chapter_id']}.json")
        except Exception:  # noqa: BLE001  (progres hanya informasi)
            continue
        if isinstance(p, dict):
            # berkas ini ditulis lewat URL presigned (bukan sumber tepercaya): hanya angka & teks pendek yang disalin
            num = lambda v: v if isinstance(v, int) and 0 <= v <= 100_000 else None  # noqa: E731
            state = {"phase": "gpu", "label": PHASE_LABEL.get(p.get("phase"), "GPU berjalan"),
                     "done": num(p.get("done")), "total": num(p.get("total")), "unit": "halaman",
                     "step": str(p["device"])[:20] if p.get("device") else None}
        elif manual:
            continue  # tetap "menunggu kode semi-manual dijalankan" (ditulis saat batch dibuat)
        else:
            state = {"phase": "gpu_wait", "label": KERNEL_LABEL.get(kernel_status, f"Kaggle: {kernel_status}")}
        try:
            progress.write(conn, r["id"], {**{k: v for k, v in state.items() if v is not None},
                                           "batch": batch_id[:8]})
        except Exception:  # noqa: BLE001
            pass


def poll(conn, st: Storage, backend, batch: dict, log=print) -> str:
    """Periksa batch berjalan; selesaikan chapter yang hasilnya sudah ada. Mengembalikan status batch.
    Batch semi yang berakhir: penunjuk notebook penjaga dikosongkan agar batch itu tidak diambil lagi."""
    status = _poll(conn, st, backend, batch, log)
    if status != "running" and is_manual(backend.name):
        try:
            set_pointer(st, str(batch["owner_id"]))
        except Exception:  # noqa: BLE001  (penjaga hanya akan mengulang batch yang sudah selesai: boros, tidak rusak)
            pass
    return status


def _poll(conn, st: Storage, backend, batch: dict, log=print) -> str:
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
    still = conn.execute("SELECT id, chapter_id FROM jobs WHERE batch_id = %s AND status = 'running'",
                         (batch_id,)).fetchall()
    jobs.heartbeat(conn, [r["id"] for r in still], BATCH_TIMEOUT)

    summary = _read_json(st, prefix + "result.json")
    status, failure = backend.status()
    if _LAST_STATUS.get(batch_id) != status:
        _LAST_STATUS[batch_id] = status
        log(f"batch {batch_id[:8]}: kernel {status} {failure}".rstrip())
    sync_progress(conn, st, prefix, still, status, is_manual(backend.name), batch_id)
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
