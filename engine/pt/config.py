"""Konfigurasi engine dari .env (dan variabel lingkungan).

Aturan: nilai secret tidak pernah dicetak, di-log, atau masuk pesan error. Gunakan `redact()` untuk setiap teks
yang mungkin memuat nilai dari lingkungan (pesan exception library pihak ketiga, log).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ.get("PT_ROOT") or Path(__file__).resolve().parents[2])

# Waktu tampilan: WIB (Jawa Barat, UTC+7, tanpa DST). Offset tetap agar tidak butuh paket tzdata di Windows.
WIB = timezone(timedelta(hours=7), "WIB")


def wib(dt: datetime | None = None) -> datetime:
    """Waktu dalam WIB. `dt` tanpa zona dianggap UTC (kolom timestamptz selalu punya zona)."""
    if dt is None:
        return datetime.now(WIB)
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(WIB)

# Nama variabel yang nilainya rahasia (dipakai redact). Tambahkan di sini bila ada secret baru.
SECRET_ENV = (
    "DATABASE_URL",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "NEON_AI_GATEWAY_TOKEN",
    "OPENROUTER_API",
    "OPENROUTER_API_KEY",
    "ZAI_API",
    "ZAI_API_KEY",
    "KAGGLE_API",
    "KAGGLE_API_TOKEN",
    "KAGGLE_KEY",
    "HUGGINGFACE_API",
)


class ConfigError(RuntimeError):
    pass


_loaded = False


def load_env() -> None:
    """Muat ROOT/.env sekali. Variabel yang sudah ada di lingkungan tidak ditimpa."""
    global _loaded
    if _loaded:
        return
    from dotenv import load_dotenv

    # PT_ENV=dev -> .env.dev menimpa nilai .env (branch Neon `dev`: database + storage terpisah dari produksi)
    stage = os.environ.get("PT_ENV")
    if stage:
        if not stage.isalnum():
            raise ConfigError("PT_ENV hanya boleh huruf/angka")
        f = ROOT / f".env.{stage}"
        if not f.exists():
            raise ConfigError(f".env.{stage} tidak ada")
        load_dotenv(f, override=False, encoding="utf-8-sig")
    env_file = ROOT / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False, encoding="utf-8-sig")
    _loaded = True


def env(name: str, default: str | None = None) -> str | None:
    load_env()
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def require(name: str) -> str:
    v = env(name)
    if not v:
        raise ConfigError(f"{name} belum diisi di .env")
    return v


def redact(text: str) -> str:
    """Ganti setiap nilai secret yang dikenal (dan bagian password URL database) dengan ***."""
    load_env()
    out = str(text)
    for name in SECRET_ENV:
        v = os.environ.get(name)
        if v and len(v) >= 6:
            out = out.replace(v, "***")
    db = os.environ.get("DATABASE_URL")
    if db:
        from urllib.parse import urlparse

        pw = urlparse(db).password
        if pw and len(pw) >= 6:
            out = out.replace(pw, "***")
    # URL presigned S3 (mis. di traceback kernel): tanda tangan & kredensial sementaranya tetap rahasia
    out = re.sub(r"(X-Amz-(?:Signature|Credential|Security-Token)=)[^&\s\"']+", r"\1***", out)
    return out


ENGINE_CONFIG_KEYS = {
    "provider": "penyedia GLM: neon | openrouter | zai",
    "glm_model": "nama model, mis. glm-5-3-flash",
    "reasoning": "mode berpikir: (kosong)=default | medium | low | high",
    "polish": "true/false: tahap koreksi chapter",
    "gpu_backend": "kaggle (otomatis) | colab (manual, skrip ditulis ke folder data)",
    "font_dialog": "path .ttf/.otf font dialog (opsional)",
    "font_sfx": "path .ttf/.otf font SFX (opsional)",
}


def engine_config_path() -> Path:
    return Path(env("PT_ENGINE_CONFIG") or ROOT / "config" / "engine.json")


def engine_options() -> dict:
    """Pengaturan engine non-rahasia dari config/engine.json (lihat ENGINE_CONFIG_KEYS)."""
    import json

    try:
        return json.loads(engine_config_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def data_dir() -> Path:
    """Data lokal PC (bukan di repo): cache kerja, profil browser (cookie situs), font, log worker."""
    base = env("PT_DATA_DIR")
    if base:
        return Path(base)
    root = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".cache")
    return Path(root) / "personal-translator"


def _default_work_dir() -> Path:
    return data_dir() / "work"


@dataclass(frozen=True)
class Settings:
    database_url: str
    s3_endpoint: str
    s3_region: str
    s3_access_key: str
    s3_secret_key: str
    bucket: str
    work_dir: Path
    owner_email: str

    def __repr__(self) -> str:  # jangan pernah menampilkan secret lewat repr
        return f"Settings(bucket={self.bucket!r}, work_dir={str(self.work_dir)!r}, owner_email={self.owner_email!r})"


def settings() -> Settings:
    return Settings(
        database_url=require("DATABASE_URL"),
        s3_endpoint=require("AWS_ENDPOINT_URL_S3"),
        s3_region=env("AWS_REGION", "ap-southeast-1"),
        s3_access_key=require("AWS_ACCESS_KEY_ID"),
        s3_secret_key=require("AWS_SECRET_ACCESS_KEY"),
        bucket=env("PT_BUCKET", "storage-private"),
        work_dir=Path(env("PT_WORK_DIR") or _default_work_dir()),
        owner_email=env("PT_OWNER_EMAIL", "owner@localhost"),
    )


def check_env() -> dict[str, bool]:
    """Status keberadaan variabel penting (hanya nama + ada/tidak, tanpa nilai)."""
    names = ("DATABASE_URL", "AWS_ENDPOINT_URL_S3", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION",
             "NEON_AI_GATEWAY_BASE_URL", "NEON_AI_GATEWAY_TOKEN", "KAGGLE_API")
    return {n: bool(env(n)) for n in names}
