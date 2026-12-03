"""Collect paralel: slot profil browser disalin dari profil utama (tanpa cache) dan dipinjam per thread."""

from __future__ import annotations

import os
import threading
import time

from pt import config, worker
from pt.collect import profiles


def _base(tmp_path):
    base = tmp_path / "browser-profile"
    (base / "Default" / "Network").mkdir(parents=True)
    (base / "Default" / "Cache").mkdir()
    (base / "Default" / "Network" / "Cookies").write_bytes(b"cf_clearance=1")
    (base / "Default" / "Cache" / "big.bin").write_bytes(b"x" * 1000)
    (base / "SingletonLock").write_text("lock")
    (base / "Local State").write_text("{}")
    return base


def test_sync_copies_without_cache_and_only_when_changed(tmp_path):
    base = _base(tmp_path)
    dest = tmp_path / "browser-profile-slot1"
    assert profiles.sync(base, dest) is True
    assert (dest / "Default" / "Network" / "Cookies").read_bytes() == b"cf_clearance=1"
    assert not (dest / "Default" / "Cache").exists() and not (dest / "SingletonLock").exists()
    assert profiles.sync(base, dest) is False  # tidak berubah: tidak disalin ulang

    cookie = base / "Default" / "Network" / "Cookies"
    cookie.write_bytes(b"cf_clearance=2")  # mis. setelah verify_site
    os.utime(cookie, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    assert profiles.sync(base, dest) is True
    assert (dest / "Default" / "Network" / "Cookies").read_bytes() == b"cf_clearance=2"


def test_slots_are_lent_to_threads(tmp_path, monkeypatch):
    base = _base(tmp_path)
    monkeypatch.setattr(profiles, "base_dir", lambda: base)
    monkeypatch.setattr(profiles, "_free", None)
    monkeypatch.setattr(config, "engine_options", lambda: {"collect_workers": 2})
    active, peak, used = [0], [0], set()
    lock = threading.Lock()

    def job():
        with profiles.acquire(log=lambda m: None) as d:
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
                used.add(d.name)
            time.sleep(0.2)
            with lock:
                active[0] -= 1

    threads = [threading.Thread(target=job) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 2  # tidak pernah lebih dari jumlah slot
    assert used == {"browser-profile-slot1", "browser-profile-slot2"}


def test_publish_workers_limit(monkeypatch):
    monkeypatch.setattr(config, "engine_options", lambda: {})
    assert worker.limits()["publish"] == 4
    monkeypatch.setattr(config, "engine_options", lambda: {"publish_workers": 6})
    assert worker.limits()["publish"] == 6
    monkeypatch.setattr(config, "engine_options", lambda: {"publish_workers": 50})
    assert worker.limits()["publish"] == 4
    assert sum(top for _, top in worker.CONFIG_LIMITS.values()) + 5 + 1 <= worker.POOL_SIZE  # cukup thread


def test_collect_workers_limit(monkeypatch):
    monkeypatch.setattr(config, "engine_options", lambda: {})
    assert worker.limits()["collect"] == 3
    monkeypatch.setattr(config, "engine_options", lambda: {"collect_workers": 9})
    assert worker.limits()["collect"] == 3
    monkeypatch.setattr(config, "engine_options", lambda: {"collect_workers": 1})
    assert worker.limits()["collect"] == 1
