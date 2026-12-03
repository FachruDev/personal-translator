"""Pemilihan backend GPU untuk batch detect.

- kaggle : mode "auto". Batch dikirim lewat Kaggle API (KaggleBackend); bisa tertahan di antrean batch Kaggle.
- colab  : mode "semi". Worker menulis skrip mandiri ke <data>/colab/colab_run.py dan mengunggahnya ke storage;
           pemilik menjalankan satu baris kode sementara (lihat batch.manual_code) di notebook Kaggle interaktif atau
           Google Colab. Skrip mengunduh/unggah lewat URL presigned, jadi worker mendeteksi hasilnya di storage dan
           melanjutkan seperti biasa.

Mode per chapter disimpan di chapters.meta.options.gpu ("auto" | "semi"); bawaan: config/engine.json "gpu_backend".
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
        return ("Batch semi-manual siap: salin kode sementara dari halaman Admin (atau tool status), tempel ke sel "
                "notebook Kaggle (GPU T4 x2, Internet ON, private) atau Colab, lalu Run. Berlaku 12 jam. "
                f"Salinan skrip: {self.last_path}")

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


MODES = {"auto": "kaggle", "semi": "colab"}


def name_for_mode(mode: str | None) -> str:
    """Opsi chapter "auto"/"semi" -> nama backend; kosong/"default" -> bawaan engine.json."""
    return MODES.get(mode or "", default_backend_name())


def is_manual(name: str) -> bool:
    return name == "colab"
