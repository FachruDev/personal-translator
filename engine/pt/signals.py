"""Sinyal berkas lokal untuk worker (dipisah dari worker.py agar actions/pipeline bisa memakainya tanpa impor
melingkar): `wake` membangunkan worker yang menganggur, `stop` meminta worker berhenti dengan rapi."""

from __future__ import annotations

import time
from pathlib import Path

from . import config


def wake_file() -> Path:
    return config.settings().work_dir / "wake"


def stop_file() -> Path:
    return config.settings().work_dir / "stop"


def wake() -> None:
    """Bangunkan worker yang sedang menunggu (dipanggil `pt add`, MCP, dsb.)."""
    p = wake_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(time.time()), encoding="utf-8")
