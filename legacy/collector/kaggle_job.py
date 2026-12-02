"""Jalankan penerjemah di GPU Kaggle dari PC, tanpa membuka browser.

Alur:
  kaggle_submit  -> unggah chapter (raw + manifest) + pipeline.py sebagai dataset PRIVAT
                    "<user>/personal-translator-queue", lalu jalankan script kernel PRIVAT
                    "<user>/personal-translator-run" dengan GPU T4 + internet.
  kaggle_check   -> cek status; bila selesai, unduh hasil ke library/<judul>/ch-XXX/id/,
                    translations.json, PDF di library/_baca/, dan status chapter -> translated.

Semua file di dataset/output dibuat datar (tanpa subfolder) dengan nama
"<series>__<folder>__<nama>", karena unggahan dataset Kaggle melewati subfolder.

Login Kaggle (sekali, di PC):  collector\\.venv\\Scripts\\kaggle.exe auth login
atau simpan token API ke  %USERPROFILE%\\.kaggle\\access_token
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

import core

ROOT = core.ROOT
PIPELINE = ROOT / "colab" / "pipeline.py"
STATE = ROOT / "collector" / ".kaggle-job.json"
DATASET_SLUG = "personal-translator-queue"
KERNEL_SLUG = "personal-translator-run"
SEP = "__"

RUNNER = r'''# Dibuat otomatis oleh personal-translator. Jangan diedit di Kaggle.
import glob, json, os, shutil, subprocess, sys, time, traceback
t0 = time.time()
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "easyocr", "bitsandbytes", "accelerate",
                "transformers>=4.57", "qwen-vl-utils"], check=False)
job_path = sorted(glob.glob("/kaggle/input/**/job.json", recursive=True))[0]
src = os.path.dirname(job_path)
sys.path.insert(0, src)
import pipeline as P
from pathlib import Path
J = json.load(open(job_path, encoding="utf-8"))
OUT = Path("/kaggle/working")
lib = Path("/kaggle/temp/lib")
if J.get("mode") == "detect":
    import stage1 as S1
    st = S1.Stage1(log=lambda m: print(m, flush=True))
    print("Mode: deteksi + inpainting", st.device, flush=True)
    for ch in J["chapters"]:
        key = ch["series"] + "__" + ch["folder"]
        d = lib / ch["series"] / ch["folder"]
        (d / "raw").mkdir(parents=True, exist_ok=True)
        for f in sorted(glob.glob(os.path.join(src, key + "__raw__*"))):
            shutil.copy(f, d / "raw" / os.path.basename(f).split("__raw__", 1)[1])
        result = {"ok": False, "mode": "detect"}
        t1 = time.time()
        try:
            det = st.process_chapter(d / "raw", d / "clean")
            for f in sorted((d / "clean").glob("*.webp")):
                shutil.copy(f, OUT / (key + "__clean__" + f.name))
            (OUT / (key + "__det.json")).write_text(json.dumps(det), encoding="utf-8")
            result.update(ok=True, pages=len(det), seconds=round(time.time() - t1, 1))
        except Exception as e:
            traceback.print_exc()
            result["error"] = repr(e)
        (OUT / (key + "__result.json")).write_text(json.dumps(result), encoding="utf-8")
    print("TOTAL", round(time.time() - t0), "detik", flush=True)
    sys.exit(0)
models = P.Models(translator=J["translator"], llm_name=J["llm_name"],
                  **({"vlm_name": J["vlm_name"]} if J.get("vlm_name") else {}))
print("Mode terjemah:", models.mode, flush=True)
for ch in J["chapters"]:
    key = ch["series"] + "__" + ch["folder"]
    d = lib / ch["series"] / ch["folder"]
    (d / "raw").mkdir(parents=True, exist_ok=True)
    shutil.copy(os.path.join(src, key + "__manifest.json"), d / "manifest.json")
    g = os.path.join(src, ch["series"] + "__glossary.json")
    if os.path.exists(g):
        shutil.copy(g, lib / ch["series"] / "glossary.json")
    for f in sorted(glob.glob(os.path.join(src, key + "__raw__*"))):
        shutil.copy(f, d / "raw" / os.path.basename(f).split("__raw__", 1)[1])
    result = {"ok": False, "mode": models.mode}
    try:
        models.context = []
        r = P.translate_chapter(models, lib, d, overwrite=True, log=lambda m: print(m, flush=True))
        for f in sorted((d / "id").glob("*.webp")):
            shutil.copy(f, OUT / (key + "__id__" + f.name))
        shutil.copy(d / "translations.json", OUT / (key + "__translations.json"))
        result.update(ok=True, seconds=r["seconds"], pages=len(list((d / "id").glob("*.webp"))))
    except Exception as e:
        traceback.print_exc()
        result["error"] = repr(e)
    (OUT / (key + "__result.json")).write_text(json.dumps(result), encoding="utf-8")
print("TOTAL", round(time.time() - t0), "detik", flush=True)
'''


# --------------------------------------------------------------------------- helpers

def _load_env() -> None:
    """Baca token Kaggle dari .env di folder project (nilai token tidak pernah dicetak).
    Mendukung KAGGLE_API_TOKEN, atau KAGGLE_API / KAGGLE_TOKEN / KAGGLE_KEY (+ KAGGLE_USERNAME untuk key lama)."""
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip().removeprefix("export ").strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v
    if not os.environ.get("KAGGLE_API_TOKEN"):
        tok = os.environ.get("KAGGLE_API") or os.environ.get("KAGGLE_TOKEN") or ""
        if tok.startswith("KGAT_"):
            os.environ["KAGGLE_API_TOKEN"] = tok
        elif tok and not os.environ.get("KAGGLE_KEY"):
            os.environ["KAGGLE_KEY"] = tok  # key lama (32 karakter) butuh KAGGLE_USERNAME juga


def account() -> dict:
    api, user = _api()
    return {"ok": True, "kaggle_user": user}


def _api():
    import contextlib
    import io

    _load_env()

    buf = io.StringIO()
    for mod, pkg in (("six", "six"), ("dotenv", "python-dotenv")):  # dependensi yang lupa disertakan library kaggle
        try:
            __import__(mod)
        except ImportError:
            import subprocess
            import sys

            subprocess.run([sys.executable, "-m", "pip", "install", "-q", pkg], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import sys as _sys

    def _purge():
        for name in [n for n in _sys.modules if n == "kaggle" or n.startswith(("kaggle.", "kagglesdk"))]:
            del _sys.modules[name]

    last_err = None
    for attempt in range(2):
        try:
            with contextlib.redirect_stdout(buf):  # library kaggle mencetak ke stdout; stdout milik protokol MCP
                from kaggle.api.kaggle_api_extended import KaggleApi

                api = KaggleApi()
                api.authenticate()
            last_err = None
            break
        except (Exception, SystemExit) as e:  # noqa: BLE001
            last_err = e
            _purge()  # sisa import gagal sebelumnya (mis. 'six' belum terpasang) -> muat ulang bersih
    if last_err is not None:
        e = last_err
        hint = ""
        if os.environ.get("KAGGLE_KEY") and not os.environ.get("KAGGLE_USERNAME"):
            hint = " Token di .env tampaknya key lama: tambahkan KAGGLE_USERNAME=<username kaggle> di .env."
        detail = f"{type(e).__name__}: {e}"
        for k in ("KAGGLE_API_TOKEN", "KAGGLE_KEY", "KAGGLE_API"):
            if os.environ.get(k):
                detail = detail.replace(os.environ[k], "***")
        printed = buf.getvalue()[-600:]
        for k in ("KAGGLE_API_TOKEN", "KAGGLE_KEY", "KAGGLE_API"):
            if os.environ.get(k):
                printed = printed.replace(os.environ[k], "***")
        raise RuntimeError("Login Kaggle gagal. Penyebab: " + detail[:500] + " | output: " + printed + hint) from e
    user = api.get_config_value("username")
    if not user:
        raise RuntimeError("Belum login Kaggle. Jalankan: collector\\.venv\\Scripts\\kaggle.exe auth login")
    return api, user


LOG = ROOT / "collector" / ".kaggle-job.log"


def _log(msg: str) -> None:
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{core._now()} {msg}\n")


def _log_tail(n: int = 15) -> list[str]:
    try:
        return LOG.read_text(encoding="utf-8").splitlines()[-n:]
    except FileNotFoundError:
        return []


def _load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_state(s: dict) -> None:
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


def _status_name(st) -> str:
    """kernels_status bisa mengembalikan objek/enum/dict tergantung versi library."""
    val = getattr(st, "status", None) if not isinstance(st, dict) else st.get("status")
    if val is None:
        val = st
    name = getattr(val, "name", None) or str(val)
    return name.split(".")[-1].lower()


def _failure(st) -> str:
    return (getattr(st, "failure_message", None) if not isinstance(st, dict) else st.get("failureMessage")) or ""


def _resolve_chapters(chapters: list[str] | None, library: Path) -> list[Path]:
    if chapters:
        out = []
        for c in chapters:
            c = c.strip().strip("/\\").replace("\\", "/")
            p = library / c
            if not (p / "manifest.json").exists():
                raise ValueError(f"Chapter tidak ditemukan di library: {c} (format: <judul>/ch-015)")
            out.append(p)
        return out
    out = []
    for mf in sorted(library.glob("*/ch-*/manifest.json")):
        m = json.loads(mf.read_text(encoding="utf-8"))
        if m.get("status") in ("collected", "queued"):
            out.append(mf.parent)
    return out


def _set_status(ch_dir: Path, status: str, **extra) -> None:
    m = json.loads((ch_dir / "manifest.json").read_text(encoding="utf-8"))
    m["status"] = status
    m["updated_at"] = core._now()
    m.update(extra)
    core._write_json(ch_dir / "manifest.json", m)
    core.update_library_index(core.ChapterRef(m["series"], m["chapter"]), m, core.LIBRARY_DIR)


def build_bundle(ch_dirs: list[Path], dest: Path, translator: str, llm_name: str, user: str) -> dict:
    """Siapkan folder dataset (datar) + metadata. Dipisah agar bisa dites tanpa Kaggle."""
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(PIPELINE, dest / "pipeline.py")
    shutil.copy(PIPELINE.parent / "stage1.py", dest / "stage1.py")
    job = {"translator": translator, "llm_name": llm_name, "chapters": [], "created_at": core._now()}
    if translator == "glm":
        job["mode"] = "detect"
    if translator == "vlm":
        job["vlm_name"] = os.environ.get("PT_VLM", "aisingapore/Qwen-SEA-LION-v4-8B-VL")
    for d in ch_dirs:
        m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        key = f"{m['series']}{SEP}{m['folder']}"
        shutil.copy(d / "manifest.json", dest / f"{key}{SEP}manifest.json")
        for f in sorted((d / "raw").iterdir()):
            shutil.copy(f, dest / f"{key}{SEP}raw{SEP}{f.name}")
        g = d.parent / "glossary.json"
        if g.exists():
            shutil.copy(g, dest / f"{m['series']}{SEP}glossary.json")
        job["chapters"].append({"series": m["series"], "folder": m["folder"], "chapter": m["chapter"]})
    (dest / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    (dest / "dataset-metadata.json").write_text(json.dumps({
        "title": DATASET_SLUG,
        "id": f"{user}/{DATASET_SLUG}",
        "licenses": [{"name": "CC0-1.0"}],
    }), encoding="utf-8")
    return job


def build_kernel(dest: Path, user: str) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "run.py").write_text(RUNNER, encoding="utf-8")
    (dest / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{user}/{KERNEL_SLUG}",
        "title": KERNEL_SLUG,
        "code_file": "run.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": True,
        "enable_internet": True,
        "dataset_sources": [f"{user}/{DATASET_SLUG}"],
        "competition_sources": [],
        "kernel_sources": [],
    }), encoding="utf-8")


def _dataset_ready(api, ds: str) -> bool:
    """Endpoint status dataset bisa 403 untuk token baru; cadangannya: cek daftar file dataset."""
    try:
        return str(api.dataset_status(ds)).lower() == "ready"
    except Exception:  # noqa: BLE001
        pass
    try:
        res = api.dataset_list_files(ds)
        files = getattr(res, "files", None)
        if files is None and isinstance(res, (list, tuple)):
            files = res
        return bool(files)
    except Exception as e:  # noqa: BLE001
        _log(f"cek dataset: {type(e).__name__}: {str(e)[:150]}")
        return False


def _dataset_exists(api, ds: str) -> bool:
    try:
        api.dataset_list_files(ds)
        return True
    except Exception:  # noqa: BLE001
        pass
    try:
        api.dataset_status(ds)
        return True
    except Exception:  # noqa: BLE001
        return False


def _push_kernel(api, user: str) -> None:
    kdir = Path(tempfile.mkdtemp(prefix="pt-kernel-"))
    try:
        build_kernel(kdir, user)
        res = api.kernels_push(str(kdir), timeout="7200", acc="NvidiaTeslaT4")
        err = getattr(res, "error", None)
        if err:
            raise RuntimeError(f"Kaggle menolak kernel: {err}")
        _log(f"kernel push OK (versi {getattr(res, 'version_number', '?')})")
    finally:
        shutil.rmtree(kdir, ignore_errors=True)


# --------------------------------------------------------------------------- tools

def submit(chapters: list[str] | None = None, translator: str = "vlm",
           llm_name: str = "Qwen/Qwen2.5-7B-Instruct") -> dict:
    """Mulai job di thread latar (unggah bisa lebih lama dari batas waktu panggilan tool)."""
    import threading

    state = _load_state()
    if state.get("phase") in ("uploading", "dataset", "running", "glm"):
        return {"ok": False, "error": "Masih ada job Kaggle berjalan. Panggil kaggle_check.", "phase": state["phase"],
                "log": _log_tail()}
    ch_dirs = _resolve_chapters(chapters, core.LIBRARY_DIR)
    if not ch_dirs:
        return {"ok": False, "error": "Tidak ada chapter berstatus 'collected' untuk diterjemahkan."}
    LOG.write_text("", encoding="utf-8")
    _save_state({"phase": "uploading", "started_at": core._now(), "chapter_dirs": [str(d) for d in ch_dirs]})
    t = threading.Thread(target=_submit_worker, args=(ch_dirs, translator, llm_name), daemon=True)
    t.start()
    return {"ok": True, "phase": "uploading",
            "chapters": [f"{d.parent.name}/{d.name}" for d in ch_dirs],
            "next": "Unggah berjalan di latar. Panggil kaggle_check untuk melihat progres."}


def _submit_worker(ch_dirs: list[Path], translator: str, llm_name: str) -> None:
    import contextlib
    import sys

    state = _load_state()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            _log("login Kaggle...")
            api, user = _api()
            _log(f"login OK sebagai {user}")
            ds = f"{user}/{DATASET_SLUG}"
            bdir = Path(tempfile.mkdtemp(prefix="pt-dataset-"))
            try:
                job = build_bundle(ch_dirs, bdir, translator, llm_name, user)
                n = len(list(bdir.iterdir()))
                size = sum(p.stat().st_size for p in bdir.iterdir()) / 1e6
                _log(f"bundle siap: {n} file, {size:.1f} MB")
                exists = _dataset_exists(api, ds)
                _log(("membuat versi baru" if exists else "membuat dataset baru") + f" {ds} (mengunggah...)")
                if exists:
                    res = api.dataset_create_version(str(bdir), version_notes=job["created_at"], quiet=True,
                                                     convert_to_csv=False, delete_old_versions=True, dir_mode="skip")
                else:
                    res = api.dataset_create_new(str(bdir), public=False, quiet=True, convert_to_csv=False,
                                                 dir_mode="skip")
                err = getattr(res, "error", None)
                if err:
                    raise RuntimeError(f"Kaggle menolak dataset: {err}")
                _log(f"unggah selesai ({getattr(res, 'url', '') or getattr(res, 'ref', '')})")
            finally:
                shutil.rmtree(bdir, ignore_errors=True)
            for d in ch_dirs:
                _set_status(d, "queued")
            state.update(phase="dataset", user=user, job=job, uploaded_at=core._now())
            _save_state(state)
            ready = False
            for _ in range(30):  # tunggu dataset diproses Kaggle (maks ~4 menit)
                time.sleep(8)
                if _dataset_ready(api, ds):
                    ready = True
                    break
            _log("dataset siap" if ready else "dataset belum siap; kaggle_check akan mencoba lagi")
            if ready:
                _push_kernel(api, user)
                state.update(phase="running", pushed_at=core._now())
                _save_state(state)
                _log(f"kernel dijalankan: https://www.kaggle.com/code/{user}/{KERNEL_SLUG}")
    except Exception as e:  # noqa: BLE001
        msg = f"{type(e).__name__}: {e}"
        for k in ("KAGGLE_API_TOKEN", "KAGGLE_KEY", "KAGGLE_API"):
            if os.environ.get(k):
                msg = msg.replace(os.environ[k], "***")
        _log("GAGAL " + msg[:800])
        state.update(phase="failed", error=msg[:800])
        _save_state(state)
        for d in ch_dirs:
            try:
                _set_status(d, "collected")
            except Exception:  # noqa: BLE001
                pass


def _live_log(api, user: str, n: int = 25) -> list[str]:
    """Ambil log kernel yang sedang berjalan (baris terakhir, tanpa baris progres pip/unduhan)."""
    try:
        raw = api.kernels_logs(f"{user}/{KERNEL_SLUG}") or ""
    except Exception as e:  # noqa: BLE001
        return [f"(log belum tersedia: {type(e).__name__})"]
    text = raw
    try:
        text = "".join(x.get("data", "") for x in json.loads(raw))
    except Exception:  # noqa: BLE001
        pass
    lines = [l.rstrip() for l in text.replace("\r", "\n").splitlines() if l.strip()]
    lines = [l for l in lines if not re.search(r"(━|█|\d+%\|)", l)]
    return lines[-n:]


def _runtime():
    """Tempat menyimpan thread yang tidak ikut di-reset saat modul ini di-reload."""
    import sys
    import types

    rt = sys.modules.get("pt_runtime")
    if rt is None:
        rt = types.ModuleType("pt_runtime")
        rt.glm_thread = None
        sys.modules["pt_runtime"] = rt
    return rt


def _start_glm(state: dict) -> None:
    import threading

    rt = _runtime()
    if rt.glm_thread is not None and rt.glm_thread.is_alive():
        return
    rt.glm_thread = threading.Thread(target=_glm_worker, daemon=True)
    rt.glm_thread.start()


def _glm_worker() -> None:
    import importlib

    import glm_stage

    importlib.reload(glm_stage)
    state = _load_state()
    results = []
    try:
        for c in state["job"]["chapters"]:
            ch_dir = core.LIBRARY_DIR / c["series"] / c["folder"]
            if not (ch_dir / "det.json").exists():
                continue
            _log(f"GLM {c['series']}/{c['folder']} ({glm_stage.settings()})")
            r = glm_stage.process_chapter(ch_dir, log=_log)
            pdf = make_pdf(ch_dir)
            _set_status(ch_dir, "translated", translated_pages=r["pages"], translator="glm",
                        glm_model=glm_stage.settings()["glm_model"], glm_requests=r["requests"])
            results.append({"chapter": f"{c['series']}/{c['folder']}", "ok": True, **r, "pdf": str(pdf)})
        state = _load_state()
        state.update(phase="done", results=results, finished_at=core._now())
        _save_state(state)
        _log("GLM selesai")
    except glm_stage.QuotaExhausted as e:
        state = _load_state()
        state.update(phase="glm_paused", error=str(e), paused_at=core._now())
        _save_state(state)
        _log("BERHENTI: " + str(e))
    except Exception as e:  # noqa: BLE001
        state = _load_state()
        msg = f"{type(e).__name__}: {str(e)[:500]}"
        # error konfigurasi/akun (model tidak tersedia, saldo, key) -> jangan diulang otomatis
        blocked = bool(re.search(r"HTTP 40[0-4]|API key", msg))
        state.update(phase="glm_blocked" if blocked else "glm_paused", error=msg, paused_at=core._now())
        _save_state(state)
        _log(f"GLM GAGAL: {msg}")


def resume_glm() -> dict:
    state = _load_state()
    if state.get("phase") not in ("glm", "glm_paused", "glm_blocked"):
        return {"ok": False, "error": f"Tidak ada tahap GLM yang tertunda (phase={state.get('phase')})."}
    state.update(phase="glm")
    state.pop("error", None)
    _save_state(state)
    _start_glm(state)
    return {"ok": True, "phase": "glm", "message": "GLM dilanjutkan (hasil yang sudah ada diambil dari cache)."}


def check() -> dict:
    state = _load_state()
    if not state.get("phase"):
        return {"ok": True, "phase": "idle", "message": "Tidak ada job Kaggle."}
    if state["phase"] == "done":
        return {"ok": True, **{k: state[k] for k in ("phase", "results") if k in state}}
    if state["phase"] == "uploading":
        return {"ok": True, "phase": "uploading", "log": _log_tail()}
    if state["phase"] == "glm_blocked":
        return {"ok": False, "phase": "glm_blocked", "error": state.get("error"), "log": _log_tail(),
                "hint": "Perlu ubah pengaturan model/key (collector/config.json atau .env), lalu lanjutkan GLM."}
    if state["phase"] in ("glm", "glm_paused"):
        rt = _runtime()
        alive = rt.glm_thread is not None and rt.glm_thread.is_alive()
        if not alive and state["phase"] == "glm":
            _start_glm(state)  # thread hilang (mis. Claude desktop di-restart) -> lanjut dari cache
            alive = True
        if state["phase"] == "glm_paused":
            from datetime import datetime, timezone

            paused = state.get("paused_at", "")
            quota = "kuota" in (state.get("error") or "").lower()
            today = datetime.now(timezone.utc).date().isoformat()
            age = time.time() - datetime.fromisoformat(paused).timestamp() if paused else 1e9
            if (quota and not paused.startswith(today)) or (not quota and age > 120):
                resume_glm()
                return {"ok": True, "phase": "glm", "message": "GLM dilanjutkan dari cache.", "log": _log_tail()}
            return {"ok": True, "phase": "glm_paused", "error": state.get("error"), "log": _log_tail(),
                    "hint": ("Kuota harian habis; kaggle_check setelah 07:00 WIB (reset UTC) akan melanjutkan otomatis."
                             if quota else "Panggil kaggle_check lagi setelah 2 menit untuk mencoba ulang.")}
        return {"ok": True, "phase": "glm", "log": _log_tail()}
    if state["phase"] == "failed":
        return {"ok": False, "phase": "failed", "error": state.get("error"), "log": _log_tail(),
                "log_tail": state.get("log_tail", "")[-2500:]}
    api, user = _api()
    if state["phase"] == "dataset":
        if not _dataset_ready(api, f"{user}/{DATASET_SLUG}"):
            return {"ok": True, "phase": "dataset", "message": "Dataset masih diproses Kaggle."}
        _push_kernel(api, user)
        state.update(phase="running", pushed_at=core._now())
        _save_state(state)
        return {"ok": True, "phase": "running", "message": "Kernel baru saja dijalankan."}

    st = api.kernels_status(f"{user}/{KERNEL_SLUG}")
    name = _status_name(st)
    if name in ("queued", "running", "new_script", "cancel_requested"):
        return {"ok": True, "phase": "running", "kaggle_status": name,
                "kernel_url": f"https://www.kaggle.com/code/{user}/{KERNEL_SLUG}",
                "log": _live_log(api, user)}
    if name not in ("complete",):
        log_tail = _download_and_import(api, user, state, only_log=True)
        state.update(phase="failed", kaggle_status=name, error=_failure(st), log_tail=log_tail)
        _save_state(state)
        for d in state["chapter_dirs"]:
            _set_status(Path(d), "collected")
        return {"ok": False, "phase": "failed", "kaggle_status": name, "failure": _failure(st), "log_tail": log_tail}

    results = _download_and_import(api, user, state)
    if state.get("job", {}).get("mode") == "detect" and any(r.get("ok") for r in results):
        state.update(phase="glm", kaggle_results=results, kaggle_done_at=core._now())
        _save_state(state)
        _start_glm(state)
        return {"ok": True, "phase": "glm", "kaggle": results,
                "message": "Deteksi & inpainting selesai di Kaggle. GLM mulai menerjemahkan di PC.", "log": _log_tail()}
    state.update(phase="done", results=results, finished_at=core._now())
    _save_state(state)
    return {"ok": True, "phase": "done", "results": results}


def _download_and_import(api, user: str, state: dict, only_log: bool = False):
    tmp = Path(tempfile.mkdtemp(prefix="pt-out-"))
    try:
        token = None
        while True:
            res = api.kernels_output(f"{user}/{KERNEL_SLUG}", str(tmp), force=True, quiet=True, page_token=token,
                                     page_size=100)
            token = res[1] if isinstance(res, tuple) else None
            if not token:
                break
        logs = sorted(tmp.rglob("*.log"))
        log_tail = ""
        if logs:
            raw = logs[0].read_text(encoding="utf-8", errors="replace")
            try:  # log Kaggle berupa JSON array {"data": "..."}
                raw = "".join(x.get("data", "") for x in json.loads(raw))
            except Exception:  # noqa: BLE001
                pass
            log_tail = raw[-3000:]
        if only_log:
            return log_tail
        files = {p.name: p for p in tmp.rglob("*") if p.is_file()}
        results = []
        for c in state["job"]["chapters"]:
            key = f"{c['series']}{SEP}{c['folder']}"
            ch_dir = core.LIBRARY_DIR / c["series"] / c["folder"]
            rj = files.get(f"{key}{SEP}result.json")
            r = json.loads(rj.read_text(encoding="utf-8")) if rj else {"ok": False, "error": "hasil tidak ditemukan"}
            if r.get("ok") and r.get("mode") == "detect":
                cdir = ch_dir / "clean"
                cdir.mkdir(parents=True, exist_ok=True)
                n = 0
                for name, p in files.items():
                    if name.startswith(f"{key}{SEP}clean{SEP}"):
                        shutil.copy(p, cdir / name.split(f"{SEP}clean{SEP}", 1)[1])
                        n += 1
                shutil.copy(files[f"{key}{SEP}det.json"], ch_dir / "det.json")
                _set_status(ch_dir, "detected")
                results.append({"chapter": f"{c['series']}/{c['folder']}", "ok": True, "pages": n,
                                "mode": "detect", "seconds": r.get("seconds")})
            elif r.get("ok"):
                out_id = ch_dir / "id"
                out_id.mkdir(parents=True, exist_ok=True)
                n = 0
                for name, p in files.items():
                    if name.startswith(f"{key}{SEP}id{SEP}"):
                        shutil.copy(p, out_id / name.split(f"{SEP}id{SEP}", 1)[1])
                        n += 1
                if f"{key}{SEP}translations.json" in files:
                    shutil.copy(files[f"{key}{SEP}translations.json"], ch_dir / "translations.json")
                pdf = make_pdf(ch_dir)
                _set_status(ch_dir, "translated", translated_pages=n, translate_seconds=r.get("seconds"),
                            translator=r.get("mode"))
                results.append({"chapter": f"{c['series']}/{c['folder']}", "ok": True, "pages": n,
                                "mode": r.get("mode"), "seconds": r.get("seconds"), "pdf": str(pdf)})
            else:
                _set_status(ch_dir, "collected")
                results.append({"chapter": f"{c['series']}/{c['folder']}", "ok": False, "error": r.get("error"),
                                "log_tail": log_tail[-1500:]})
        return results
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def make_pdf(ch_dir: Path) -> Path:
    try:
        from PIL import Image
    except ImportError:  # pillow belum ada di venv lama
        import subprocess
        import sys

        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pillow"], check=True)
        from PIL import Image
    m = json.loads((ch_dir / "manifest.json").read_text(encoding="utf-8"))
    pages = sorted((ch_dir / "id").glob("*.webp"))
    out_dir = core.LIBRARY_DIR / "_baca"
    out_dir.mkdir(parents=True, exist_ok=True)
    title = re.sub(r'[\\/:*?"<>|]', "", m.get("series_title") or m["series"])
    pdf = out_dir / f"{title} - Ch {m['chapter']} (ID).pdf"
    imgs = [Image.open(p).convert("RGB") for p in pages]
    imgs[0].save(pdf, "PDF", save_all=True, append_images=imgs[1:], resolution=150, quality=85)
    return pdf
