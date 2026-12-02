"""Penjaga kualitas D6 (docs/worker-design.md §10): kode baru harus berperilaku sama persis dengan kode lama.

Tidak memanggil API: `requests.post` diganti tiruan yang menjawab dari glm_cache.json lama, jadi kedua kode
menerima jawaban yang sama. Butuh library lama di Drive (PT_LEGACY_LIB); dilewati bila tidak ada.

1. test_prompt_snapshot  : urutan + isi setiap permintaan ke GLM (terjemah & koreksi) identik byte per byte.
2. test_render_identical : halaman hasil render kode baru identik per piksel dengan kode lama.
3. test_render_matches_published : render ulang dari cache final identik dengan id/ yang sudah dibaca pemilik.
"""

import io
import json
import os
import shutil
import sys
import time
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
LEGACY_LIB = Path(os.environ.get("PT_LEGACY_LIB", r"G:\My Drive\personal-translator\library"))
SERIES = "the-secret-of-the-partner-next-to-you"
CHAPTERS = ["ch-015", "ch-016"]
pytestmark = pytest.mark.skipif(not (LEGACY_LIB / SERIES / "ch-016" / "det.json").exists(),
                                reason="library lama tidak ada")


class FakeResp:
    def __init__(self, data):
        self.status_code = 200
        self._data = data
        self.text = json.dumps(data)

    def json(self):
        return self._data


def fake_post_factory(legacy_cache: dict, calls: list):
    from pt.translate.prompts import POLISH_SYSTEM

    def post(url, headers=None, json=None, timeout=None):  # noqa: A002 (nama parameter mengikuti requests)
        calls.append({"url": url, "headers": headers, "body": json})
        usage = {"prompt_tokens": 10, "completion_tokens": 5}
        if json["messages"][0]["content"] == POLISH_SYSTEM:
            return FakeResp({"choices": [{"message": {"content": "[]"}}], "usage": usage})
        ids = [p["text"][3:-1] for p in json["messages"][1]["content"]
               if p["type"] == "text" and p["text"].startswith("ID ")]
        arr = []
        for i in ids:
            c = legacy_cache.get(i, {"cat": "other", "en": "", "tr": ""})
            arr.append({"id": i, "cat": c["cat"], "en": c["en"], "tr": c.get("tr_before_polish", c["tr"])})
        return FakeResp({"choices": [{"message": {"content": __import__("json").dumps(arr, ensure_ascii=False)}}],
                         "usage": usage})

    return post


def _pixels(img_or_bytes) -> bytes:
    im = Image.open(io.BytesIO(img_or_bytes)) if isinstance(img_or_bytes, bytes) else img_or_bytes
    return im.convert("RGB").tobytes()


@pytest.fixture(scope="module")
def legacy():
    sys.path.insert(0, str(ROOT / "legacy" / "collector"))
    import glm_stage  # noqa: E402

    from pt.translate.render import font_dir

    glm_stage.FONT_DIR = font_dir()  # font yang sama dengan engine baru (tanpa unduh ulang)
    return glm_stage


@pytest.fixture
def fake_env(monkeypatch):
    monkeypatch.setenv("NEON_AI_GATEWAY_BASE_URL", "https://gateway.invalid")
    monkeypatch.setenv("NEON_AI_GATEWAY_TOKEN", "test-token-not-real")
    monkeypatch.delenv("PT_GLM_MODEL", raising=False)
    monkeypatch.setattr(time, "sleep", lambda s: None)


def _copy_chapter(tmp: Path, ch: str) -> Path:
    src = LEGACY_LIB / SERIES
    dst = tmp / SERIES / ch
    dst.mkdir(parents=True)
    shutil.copy(src / "glossary.json", tmp / SERIES / "glossary.json")
    shutil.copy(src / ch / "det.json", dst / "det.json")
    shutil.copytree(src / ch / "raw", dst / "raw")
    shutil.copytree(src / ch / "clean", dst / "clean")
    return dst


def _new_pipeline(ch_dir: Path, calls: list, legacy_cache: dict, monkeypatch):
    import requests

    from pt.translate.glm import needs_polish, polish_chapter, translate_chapter
    from pt.translate.llm import Usage
    from pt.translate.regions import page_regions

    monkeypatch.setattr(requests, "post", fake_post_factory(legacy_cache, calls))
    det = json.loads((ch_dir / "det.json").read_text(encoding="utf-8"))
    glossary = json.loads((ch_dir.parent / "glossary.json").read_text(encoding="utf-8"))
    pages = sorted(det)
    regions = {p: page_regions(p, det[p]) for p in pages}
    cache: dict = {}
    usage = Usage()
    load = lambda p: Image.open(next((ch_dir / "raw").glob(p + ".*"))).convert("RGB")  # noqa: E731
    translate_chapter(pages, regions, load, glossary, cache, usage, log=lambda m: None, sleep=lambda s: None)
    if needs_polish(pages, cache):
        polish_chapter(pages, regions, glossary, cache, usage, log=lambda m: None, sleep=lambda s: None)
    return pages, regions, cache, usage


@pytest.mark.parametrize("ch", CHAPTERS)
def test_prompt_snapshot_and_render_identical(ch, legacy, fake_env, tmp_path, monkeypatch):
    import requests

    from pt.translate.regions import DEFAULT_TRANSLATE
    from pt.translate.render import encode_webp, render_page

    legacy_cache = json.loads((LEGACY_LIB / SERIES / ch / "glm_cache.json").read_text(encoding="utf-8"))

    # --- kode lama (di salinan sementara; tidak menyentuh Drive)
    old_dir = _copy_chapter(tmp_path / "old", ch)
    old_calls: list = []
    monkeypatch.setattr(requests, "post", fake_post_factory(legacy_cache, old_calls))
    legacy.process_chapter(old_dir, log=lambda m: None)
    old_cache = json.loads((old_dir / "glm_cache.json").read_text(encoding="utf-8"))

    # --- kode baru
    new_dir = _copy_chapter(tmp_path / "new", ch)
    new_calls: list = []
    pages, regions, cache, usage = _new_pipeline(new_dir, new_calls, legacy_cache, monkeypatch)

    # 1. permintaan identik (jumlah, urutan, URL, header, body termasuk potongan gambar base64)
    assert len(new_calls) == len(old_calls) > 0
    for i, (a, b) in enumerate(zip(old_calls, new_calls)):
        assert a == b, f"permintaan ke-{i + 1} berbeda"
    assert cache == old_cache
    assert usage.requests == len(old_calls)

    # 2. render identik per piksel (setelah encode WEBP q88 yang sama)
    glossary = json.loads((new_dir.parent / "glossary.json").read_text(encoding="utf-8"))
    cats = set(glossary.get("translate") or DEFAULT_TRANSLATE)
    for p in pages:
        raw = Image.open(next((new_dir / "raw").glob(p + ".*")))
        clean = Image.open(new_dir / "clean" / f"{p}.webp").convert("RGB")
        new_bytes = encode_webp(render_page(raw, clean, regions[p], cache, cats))
        assert _pixels(new_bytes) == _pixels((old_dir / "id" / f"{p}.webp").read_bytes()), f"halaman {p} berbeda"


@pytest.mark.parametrize("ch", CHAPTERS)
def test_render_matches_published(ch):
    """Render ulang dari cache final (setelah koreksi) = halaman id/ yang sudah dibaca pemilik."""
    from pt.translate.regions import DEFAULT_TRANSLATE, page_regions
    from pt.translate.render import encode_webp, render_page

    d = LEGACY_LIB / SERIES / ch
    det = json.loads((d / "det.json").read_text(encoding="utf-8"))
    cache = json.loads((d / "glm_cache.json").read_text(encoding="utf-8"))
    glossary = json.loads((d.parent / "glossary.json").read_text(encoding="utf-8"))
    cats = set(glossary.get("translate") or DEFAULT_TRANSLATE)
    diff = []
    for p in sorted(det):
        raw = Image.open(next((d / "raw").glob(p + ".*")))
        clean = Image.open(d / "clean" / f"{p}.webp").convert("RGB")
        new_bytes = encode_webp(render_page(raw, clean, page_regions(p, det[p]), cache, cats))
        if _pixels(new_bytes) != _pixels((d / "id" / f"{p}.webp").read_bytes()):
            diff.append(p)
    assert not diff, f"{len(diff)} halaman berbeda dari id/ yang terbit: {diff[:10]}"
