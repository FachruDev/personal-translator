"""Tahap `request`: permintaan pengelola dari web dijalankan lewat `pt.actions` (logika sama dengan CLI/MCP).

Payload (dibuat web, divalidasi lagi di sini karena berasal dari luar proses). Ketiga aksi menerima juga
"gpu"?: "auto|semi|default" (mode GPU tahap deteksi untuk chapter itu). add_urls & import_zip menerima
"review"?: true (berhenti setelah gambar terambil sampai diperiksa pemilik).
  {"action": "review",     "chapter_id": "<uuid>", "delete": [3, 17], "proceed": true}
  {"action": "add_urls",   "urls": [...], "reasoning"?: "low|medium|high|default"}
  {"action": "import_zip", "key": "<owner>/uploads/<nama>.zip", "series": "...", "chapter": "16",
                           "title"?: "...", "site"?: "toonz.to", "reasoning"?: ...}
  {"action": "retry",      "chapter_id": "<uuid>", "stage": "collect|detect|translate|publish",
                           "reasoning"?: ..., "fresh"?: bool}
Hasil dicatat di job_events dan di payload job (`result`) agar tampil di halaman pengelola.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from .. import actions, jobs
from ..storage import Storage

MAX_URLS = 50
MAX_ZIP_BYTES = 300_000_000
REASONING = (None, "default", "low", "medium", "high")
GPU_MODES = (None, "default", "auto", "semi")


def _reasoning(p: dict):
    r = p.get("reasoning") or None
    if r not in REASONING:
        raise jobs.PermanentError(f"reasoning tidak dikenal: {r!r}")
    return r


def _gpu(p: dict):
    g = p.get("gpu") or None
    if g not in GPU_MODES:
        raise jobs.PermanentError(f"mode GPU tidak dikenal: {g!r}")
    return g


def _review_flag(p: dict):
    r = p.get("review")
    if r not in (None, True, False):
        raise jobs.PermanentError("review harus true/false")
    return r


def _uuid(v) -> str:
    try:
        return str(uuid.UUID(str(v)))
    except ValueError:
        raise jobs.PermanentError("chapter_id tidak valid") from None


def _review(p: dict) -> dict:
    delete = p.get("delete") or []
    if not isinstance(delete, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in delete):
        raise jobs.PermanentError("delete harus daftar nomor halaman")
    return actions.review("", delete, proceed=bool(p.get("proceed")), chapter_id=_uuid(p.get("chapter_id")))


def _add_urls(p: dict, log) -> dict:
    urls = p.get("urls")
    if not isinstance(urls, list) or not urls or not all(isinstance(u, str) for u in urls):
        raise jobs.PermanentError("urls harus daftar teks")
    if len(urls) > MAX_URLS:
        raise jobs.PermanentError(f"maks {MAX_URLS} link per permintaan")
    res = actions.add_urls([u.strip() for u in urls if u.strip()], reasoning=_reasoning(p), gpu=_gpu(p),
                           review=_review_flag(p))
    ok = sum(1 for r in res if not r.get("error"))
    log(f"request add_urls: {ok}/{len(res)} link diterima")
    return {"items": res, "accepted": ok}


def _import_zip(conn, st: Storage, owner_id: str, p: dict, log) -> dict:
    key = p.get("key")
    if not isinstance(key, str) or not key.startswith(f"{owner_id}/uploads/") or ".." in key:
        raise jobs.PermanentError("kunci unggahan tidak valid")
    for f, limit in (("series", 120), ("chapter", 8)):
        if not isinstance(p.get(f), str) or not p[f].strip() or len(p[f]) > limit:
            raise jobs.PermanentError(f"{f} wajib diisi (maks {limit} karakter)")
    if not re.fullmatch(r"\d{1,5}(\.\d{1,2})?", p["chapter"].strip()):
        raise jobs.PermanentError("nomor chapter tidak valid")
    if len(p.get("title") or "") > 200 or not re.fullmatch(r"[a-z0-9.-]{0,100}", (p.get("site") or "").lower()):
        raise jobs.PermanentError("title/site tidak valid")
    size = st.size(key)
    if size is None or size > MAX_ZIP_BYTES:
        raise jobs.PermanentError(f"zip tidak ada atau lebih dari {MAX_ZIP_BYTES // 1_000_000} MB")
    tmp = Path(tempfile.mkdtemp(prefix="pt-upload-"))
    try:
        path = tmp / f"{uuid.uuid4().hex}.zip"
        st.download_to(key, path)  # streaming ke disk, bukan seluruhnya di memori
        res = actions.import_local(str(path), p["series"], p["chapter"], title=p.get("title"),
                                   site=p.get("site"), reasoning=_reasoning(p), gpu=_gpu(p),
                                   review=_review_flag(p), log=log)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    st.delete(key)  # unggahan sudah menjadi halaman raw di storage
    return {"chapter_id": res["chapter_id"], "series": res["series"], "chapter": res["chapter"],
            "pages": res["pages"], "skipped": len(res["skipped"])}


def _retry(p: dict) -> dict:
    cid = p.get("chapter_id")
    try:
        uuid.UUID(str(cid))
    except ValueError:
        raise jobs.PermanentError("chapter_id tidak valid") from None
    return actions.retry("", p.get("stage") or "collect", reasoning=_reasoning(p), fresh=bool(p.get("fresh")),
                         chapter_id=str(cid), gpu=_gpu(p))


def run(conn, st: Storage, job: dict, log=print) -> dict:
    p = job["payload"] or {}
    action = p.get("action")
    if action == "add_urls":
        result = _add_urls(p, log)
    elif action == "import_zip":
        result = _import_zip(conn, st, str(job["owner_id"]), p, log)
    elif action == "retry":
        result = _retry(p)
    elif action == "review":
        result = _review(p)
    else:
        raise jobs.PermanentError(f"aksi tidak dikenal: {action!r}")
    conn.execute("UPDATE jobs SET payload = payload || %s::jsonb WHERE id = %s",
                 (json.dumps({"result": result}, ensure_ascii=False, default=str), job["id"]))
    jobs.event(conn, f"request {action}: {json.dumps(result, ensure_ascii=False, default=str)[:600]}",
               job_id=job["id"])
    return result
