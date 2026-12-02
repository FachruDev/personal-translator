"""Pekerjaan GLM di latar (dipanggil dari tool MCP): bandingkan model, jalankan ulang GLM satu chapter."""

from __future__ import annotations

import importlib
import json
import threading
import time
from pathlib import Path

import core

STATUS = core.ROOT / "collector" / ".glm-job.json"


def _runtime():
    import sys
    import types

    rt = sys.modules.get("pt_runtime")
    if rt is None:
        rt = types.ModuleType("pt_runtime")
        rt.glm_thread = None
        sys.modules["pt_runtime"] = rt
    if not hasattr(rt, "glm_job_thread"):
        rt.glm_job_thread = None
    return rt


def _write(d: dict) -> None:
    STATUS.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def status() -> dict:
    try:
        d = json.loads(STATUS.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"phase": "idle"}
    rt = _runtime()
    d["running"] = bool(rt.glm_job_thread and rt.glm_job_thread.is_alive())
    d["log"] = d.get("log", [])[-20:]
    return d


def _start(kind: str, target, **info) -> dict:
    rt = _runtime()
    if rt.glm_job_thread and rt.glm_job_thread.is_alive():
        return {"ok": False, "error": "Masih ada pekerjaan GLM berjalan. Cek dengan glm_status."}
    state = {"phase": "running", "kind": kind, "started_at": core._now(), "log": [], **info}
    _write(state)

    def log(msg: str) -> None:
        state["log"].append(f"{time.strftime('%H:%M:%S')} {msg}")
        _write(state)

    def run():
        try:
            res = target(log)
            state.update(phase="done", result=res, finished_at=core._now())
        except Exception as e:  # noqa: BLE001
            state.update(phase="failed", error=f"{type(e).__name__}: {str(e)[:600]}")
        _write(state)

    rt.glm_job_thread = threading.Thread(target=run, daemon=True)
    rt.glm_job_thread.start()
    return {"ok": True, "phase": "running", "next": "Cek progres dengan glm_status."}


def _chapter_dir(chapter: str) -> Path:
    d = core.LIBRARY_DIR / chapter.strip().strip("/\\").replace("\\", "/")
    if not (d / "det.json").exists():
        raise ValueError(f"det.json tidak ada di {d} (jalankan kaggle_submit dengan translator='glm' dulu).")
    return d


def compare(chapter: str, pages: list[str], models: list[dict]) -> dict:
    import glm_stage

    importlib.reload(glm_stage)
    d = _chapter_dir(chapter)
    return _start("compare", lambda log: glm_stage.compare(d, pages, models, log=log),
                  chapter=chapter, pages=pages, models=models)


def run(chapter: str, provider: str | None, model: str | None) -> dict:
    import glm_stage
    import kaggle_job

    importlib.reload(glm_stage)
    d = _chapter_dir(chapter)

    def job(log):
        r = glm_stage.process_chapter(d, log=log, provider=provider, model=model)
        pdf = kaggle_job.make_pdf(d)
        kaggle_job._set_status(d, "translated", translated_pages=r["pages"], translator="glm",
                               glm_model=model or glm_stage.settings()["glm_model"])
        return {**r, "pdf": str(pdf)}

    return _start("run", job, chapter=chapter, provider=provider, model=model)
