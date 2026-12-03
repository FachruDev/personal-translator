"""Profil Chromium untuk collect paralel.

Chromium mengunci satu folder profil per proses, jadi beberapa collect bersamaan butuh folder masing-masing.
- Profil utama (`browser.profile_dir()`): sumber cookie & hasil verifikasi anti-bot (`verify_site` membukanya).
  Collect TIDAK memakainya langsung, sehingga bisa disalin kapan saja tanpa berkas terkunci.
- Slot 1..N (`browser-profile-slot<n>`): salinan profil utama tanpa cache (±2 MB). Disalin ulang otomatis bila
  profil utama berubah (mis. setelah verifikasi), ditandai berkas `.pt-sync`.

Jumlah slot = engine.json "collect_workers" (bawaan 3; maks 5 agar situs tidak melihat terlalu banyak sesi sekaligus).
"""

from __future__ import annotations

import queue
import shutil
import threading
from contextlib import contextmanager
from pathlib import Path

from .. import config

DEFAULT_WORKERS = 3
MAX_WORKERS = 5
MARKER = ".pt-sync"
# cache & berkas kunci tidak perlu (dan sebagian terkunci saat browser berjalan)
SKIP = {"Cache", "Code Cache", "GPUCache", "GrShaderCache", "ShaderCache", "DawnCache", "DawnGraphiteCache",
        "DawnWebGPUCache", "GPUPersistentCache", "Crashpad", "component_crx_cache", "extensions_crx_cache",
        "Service Worker", "blob_storage", "SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile",
        "BrowserMetrics", "Safe Browsing", "OptimizationGuideModelsManifest", MARKER}
# berkas penanda perubahan profil utama (cookie, local storage, status browser)
WATCH = ("Default/Network/Cookies", "Default/Local Storage/leveldb", "Default/Preferences", "Local State")

_lock = threading.Lock()
_free: queue.Queue | None = None
_size = 0


def collect_workers() -> int:
    n = config.engine_options().get("collect_workers")
    return n if isinstance(n, int) and 1 <= n <= MAX_WORKERS else DEFAULT_WORKERS


def base_dir() -> Path:
    from .browser import profile_dir

    return profile_dir()


def slot_dir(n: int) -> Path:
    b = base_dir()
    return b.with_name(f"{b.name}-slot{n}")


def signature(base: Path) -> str:
    """Penanda versi profil utama: waktu ubah & ukuran berkas yang memuat cookie/penyimpanan."""
    parts = []
    for rel in WATCH:
        p = base / rel
        if p.is_dir():
            files = [f for f in p.rglob("*") if f.is_file()]
            parts.append(f"{rel}:{max((f.stat().st_mtime_ns for f in files), default=0)}:{len(files)}")
        elif p.exists():
            st = p.stat()
            parts.append(f"{rel}:{st.st_mtime_ns}:{st.st_size}")
    return "|".join(parts)


def _ignore(_dir: str, names: list[str]) -> set[str]:
    return {n for n in names if n in SKIP}


def sync(base: Path, dest: Path) -> bool:
    """Salin profil utama ke `dest` bila belum ada atau profil utama berubah. Mengembalikan True bila disalin."""
    sig = signature(base)
    marker = dest / MARKER
    if marker.exists() and marker.read_text(encoding="utf-8") == sig:
        return False
    shutil.rmtree(dest, ignore_errors=True)
    if base.exists():
        try:
            shutil.copytree(base, dest, ignore=_ignore, dirs_exist_ok=True)
        except shutil.Error:
            # sebagian berkas terkunci (profil utama sedang dibuka, mis. verify_site): pakai salinan sebagian,
            # tanpa penanda, sehingga dicoba salin ulang saat slot ini dipinjam lagi
            return True
    else:
        dest.mkdir(parents=True, exist_ok=True)
    marker.write_text(sig, encoding="utf-8")
    return True


def _queue() -> queue.Queue:
    global _free, _size
    with _lock:
        if _free is None:
            _size = collect_workers()
            _free = queue.Queue()
            for n in range(1, _size + 1):
                _free.put(n)
        return _free


@contextmanager
def acquire(log=print):
    """Pinjam satu slot profil (menunggu bila semua sedang dipakai); disinkronkan dari profil utama dulu."""
    q = _queue()
    n = q.get()
    try:
        dest = slot_dir(n)
        if sync(base_dir(), dest):
            log(f"profil slot {n} disalin dari profil utama")
        yield dest
    finally:
        q.put(n)
