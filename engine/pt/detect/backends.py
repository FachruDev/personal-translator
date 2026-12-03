"""Pemilihan backend GPU untuk batch detect (config/engine.json: "gpu_backend").

- kaggle : otomatis lewat Kaggle API (KaggleBackend).
- colab  : manual (cadangan). Worker menulis skrip mandiri ke <data>/colab/colab_run.py; pemilik menjalankannya
           di Google Colab (GPU T4). Skrip mengunduh/unggah lewat URL presigned yang sama, jadi worker mendeteksi
           hasilnya di storage dan melanjutkan seperti biasa. Colab tidak punya API resmi untuk menjalankan notebook.
"""

from __future__ import annotations

import time
from pathlib import Path

from .. import config


class ColabBackend:
    name = "colab"

    def __init__(self):
        self.last_path: Path | None = None

    def push(self, source: str, gpu: bool = True):
        d = config.data_dir() / "colab"
        d.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        (d / f"run_{stamp}.py").write_text(source, encoding="utf-8")
        latest = d / "colab_run.py"
        latest.write_text(source, encoding="utf-8")
        self.last_path = latest
        return None

    def describe(self) -> str:
        return (f"Skrip GPU manual siap: {self.last_path}. Tempel isinya ke notebook Kaggle (GPU, Internet ON, "
                "private) atau Google Colab (T4), lalu jalankan. URL di dalamnya berlaku 12 jam.")

    def status(self) -> tuple[str, str]:
        return "running", ""  # selesai ditandai oleh result.json di storage

    def log_tail(self, n: int = 3000) -> str:
        return ""


def get_backend(name: str):
    if name == "kaggle":
        from .kaggle_api import KaggleBackend

        return KaggleBackend()
    if name == "colab":
        return ColabBackend()
    raise ValueError(f"gpu_backend tidak dikenal: {name!r} (kaggle | colab)")


def default_backend_name() -> str:
    return config.engine_options().get("gpu_backend") or "kaggle"
