"""Tiruan untuk tes integrasi: Object Storage di memori, backend GPU yang "menjalankan" stage1 dari data lama."""

from __future__ import annotations

import json
import threading
from pathlib import Path


class FakeStorage:
    bucket = "fake"

    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.lock = threading.Lock()

    def put_bytes(self, key, data, ctype=None):
        with self.lock:
            self.objects[key] = bytes(data)

    def put_file(self, key, path, ctype=None):
        self.put_bytes(key, Path(path).read_bytes())

    def get_bytes(self, key):
        if key not in self.objects:
            raise RuntimeError(f"Storage: NoSuchKey {key}")
        return self.objects[key]

    def download_to(self, key, path):
        Path(path).write_bytes(self.get_bytes(key))

    def head(self, key):
        if key not in self.objects:
            return None
        return {"ContentLength": len(self.objects[key]),
                "LastModified": getattr(self, "objects_meta", {}).get(key)}

    def size(self, key):
        h = self.head(key)
        return None if h is None else h["ContentLength"]

    def list_keys(self, prefix):
        return sorted(k for k in self.objects if k.startswith(prefix))

    def delete(self, key):
        self.objects.pop(key, None)

    def presign_get(self, key, expires=0):
        return "fake://get/" + key

    def presign_put(self, key, expires=0):
        return "fake://put/" + key


def _key(url: str) -> str:
    return url.split("/", 3)[3]


class FakeBackend:
    """Saat push: baca manifest, unggah clean + det dari library lama (seolah stage1 berjalan), tulis result."""

    name = "fake"

    def __init__(self, st: FakeStorage, legacy_dir: Path, fail_chapters: set[str] | None = None):
        self.st, self.legacy_dir, self.fail = st, legacy_dir, fail_chapters or set()
        self.pushes: list[str] = []

    def push(self, source: str, gpu: bool = True):
        self.pushes.append(source)
        murl = json.loads(source.split("MANIFEST_URL = ", 1)[1].split("\n", 1)[0])
        m = json.loads(self.st.get_bytes(_key(murl)))
        det_all = json.loads((self.legacy_dir / "det.json").read_text(encoding="utf-8"))
        for ch in m["chapters"]:
            if ch["chapter_id"] in self.fail:
                res = {"chapter_id": ch["chapter_id"], "ok": False, "error": "RuntimeError('tiruan gagal')"}
            else:
                det = {}
                for p in ch["pages"]:
                    stem = Path(p["name"]).stem
                    self.st.put_bytes(_key(p["put_clean"]), (self.legacy_dir / "clean" / f"{stem}.webp").read_bytes())
                    det[stem] = det_all[stem]
                self.st.put_bytes(_key(ch["put_det"]), json.dumps(det).encode())
                res = {"chapter_id": ch["chapter_id"], "ok": True, "pages": len(det), "seconds": 1.0}
            self.st.put_bytes(_key(ch["put_result"]), json.dumps(res).encode())
        self.st.put_bytes(_key(m["put_result"]), json.dumps({"seconds": 12.5, "chapters": []}).encode())
        return len(self.pushes)

    def status(self):
        return "complete", ""

    def log_tail(self, n=3000):
        return "(log tiruan)"
