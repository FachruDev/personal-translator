"""Akses Kaggle API (login dari .env, push kernel, status, log). Token tidak pernah dicetak.

Login: KAGGLE_API berisi token baru (awalan KGAT_) -> KAGGLE_API_TOKEN; token lama 32 karakter -> KAGGLE_KEY
(+ KAGGLE_USERNAME). Sama dengan collector/kaggle_job.py.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from .. import config

KERNEL_SLUG = "personal-translator-stage1"


def _map_token() -> None:
    config.load_env()
    if not os.environ.get("KAGGLE_API_TOKEN"):
        tok = os.environ.get("KAGGLE_API") or os.environ.get("KAGGLE_TOKEN") or ""
        if tok.startswith("KGAT_"):
            os.environ["KAGGLE_API_TOKEN"] = tok
        elif tok and not os.environ.get("KAGGLE_KEY"):
            os.environ["KAGGLE_KEY"] = tok


def _purge_kaggle_modules() -> None:
    for name in [n for n in sys.modules if n == "kaggle" or n.startswith(("kaggle.", "kagglesdk"))]:
        del sys.modules[name]


def api():
    """(KaggleApi terautentikasi, username)."""
    _map_token()
    buf = io.StringIO()
    last = None
    for _ in range(2):
        try:
            with contextlib.redirect_stdout(buf):  # library kaggle mencetak ke stdout (milik protokol MCP)
                from kaggle.api.kaggle_api_extended import KaggleApi

                k = KaggleApi()
                k.authenticate()
            last = None
            break
        except (Exception, SystemExit) as e:  # noqa: BLE001
            last = e
            _purge_kaggle_modules()
    if last is not None:
        raise RuntimeError(config.redact(f"Login Kaggle gagal: {type(last).__name__}: {last} | {buf.getvalue()[-400:]}"))
    user = k.get_config_value("username")
    if not user:
        raise RuntimeError("Belum login Kaggle (isi KAGGLE_API di .env).")
    return k, user


def status_name(st) -> str:
    """kernels_status bisa mengembalikan objek/enum/dict tergantung versi library."""
    val = getattr(st, "status", None) if not isinstance(st, dict) else st.get("status")
    if val is None:
        val = st
    name = getattr(val, "name", None) or str(val)
    return name.split(".")[-1].lower()


def failure_message(st) -> str:
    return (getattr(st, "failure_message", None) if not isinstance(st, dict) else st.get("failureMessage")) or ""


class KaggleBackend:
    """Satu kernel script privat (GPU T4 + internet) yang isinya diganti setiap batch."""

    name = "kaggle"

    def __init__(self, slug: str = KERNEL_SLUG):
        self.slug = slug
        self._api = None
        self.user = None

    def _ensure(self):
        if self._api is None:
            self._api, self.user = api()
        return self._api

    @property
    def ref(self) -> str:
        self._ensure()
        return f"{self.user}/{self.slug}"

    @property
    def url(self) -> str:
        return f"https://www.kaggle.com/code/{self.ref}"

    def push(self, source: str, gpu: bool = True) -> int | None:
        k = self._ensure()
        kdir = Path(tempfile.mkdtemp(prefix="pt-kernel-"))
        try:
            (kdir / "run.py").write_text(source, encoding="utf-8")
            (kdir / "kernel-metadata.json").write_text(json.dumps({
                "id": self.ref, "title": self.slug, "code_file": "run.py", "language": "python",
                "kernel_type": "script", "is_private": True, "enable_gpu": gpu, "enable_internet": True,
                "dataset_sources": [], "competition_sources": [], "kernel_sources": [],
            }), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                kw = {"timeout": "7200"}
                if gpu:
                    kw["acc"] = "NvidiaTeslaT4"
                res = k.kernels_push(str(kdir), **kw)
            err = getattr(res, "error", None)
            if err:
                raise RuntimeError(config.redact(f"Kaggle menolak kernel: {err}"))
            return getattr(res, "version_number", None)
        finally:
            shutil.rmtree(kdir, ignore_errors=True)

    def status(self) -> tuple[str, str]:
        k = self._ensure()
        with contextlib.redirect_stdout(io.StringIO()):
            st = k.kernels_status(self.ref)
        return status_name(st), failure_message(st)

    def log_tail(self, n: int = 3000) -> str:
        k = self._ensure()
        d = Path(tempfile.mkdtemp(prefix="pt-kout-"))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                k.kernels_output(self.ref, str(d), force=True, quiet=True)
            logs = sorted(d.rglob("*.log"))
            if not logs:
                return ""
            raw = logs[0].read_text(encoding="utf-8", errors="replace")
            try:  # log Kaggle berupa JSON array {"data": "..."}
                raw = "".join(x.get("data", "") for x in json.loads(raw))
            except Exception:  # noqa: BLE001
                pass
            return config.redact(raw[-n:])
        except Exception as e:  # noqa: BLE001
            return config.redact(f"(log tidak tersedia: {type(e).__name__}: {e})")
        finally:
            shutil.rmtree(d, ignore_errors=True)
