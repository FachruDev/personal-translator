import json
import os
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from pt import config
from pt.legacy_import import _source
from pt.storage import chapter_number_str, chapter_prefix, content_type, det_key, page_key
from pt.translate.regions import page_regions, region_key

ROOT = Path(__file__).resolve().parents[2]
LEGACY_LIB = Path(os.environ.get("PT_LEGACY_LIB", r"G:\My Drive\personal-translator\library"))
SERIES = "the-secret-of-the-partner-next-to-you"


@pytest.mark.parametrize("raw,expected", [(15, "15"), ("015", "15"), ("15.5", "15.5"), (Decimal("15.50"), "15.5"),
                                          (Decimal("100"), "100"), ("0.5", "0.5")])
def test_chapter_number_str(raw, expected):
    assert chapter_number_str(raw) == expected


def test_keys():
    o = "u1"
    assert chapter_prefix(o, "s", Decimal("16")) == "u1/s/16/"
    assert page_key(o, "s", 16, "raw", 3) == "u1/s/16/raw/003.webp"
    assert page_key(o, "s", "15.5", "out", 12, ".jpg") == "u1/s/15.5/out/012.jpg"
    assert det_key(o, "s", 16) == "u1/s/16/det.json"
    with pytest.raises(ValueError):
        page_key(o, "s", 1, "id", 1)


def test_content_type():
    assert content_type("a/001.webp") == "image/webp"
    assert content_type("det.json") == "application/json"


def test_region_key_stable():
    assert region_key(3, [10, 20, 30.0, 40], "text_free") == "3:text_free:10,20,30,40"
    # kotak identik dengan label berbeda (ch-15 hal. 61) harus menghasilkan kunci berbeda
    assert region_key(61, [46, 229, 1225, 1369], "text_bubble") != region_key(61, [46, 229, 1225, 1369], "text_free")


@pytest.mark.skipif(not (LEGACY_LIB / SERIES / "ch-016" / "det.json").exists(), reason="library lama tidak ada")
@pytest.mark.parametrize("ch", ["ch-015", "ch-016"])
def test_region_keys_unique_per_page(ch):
    det = json.loads((LEGACY_LIB / SERIES / ch / "det.json").read_text(encoding="utf-8"))
    for page, info in det.items():
        keys = [region_key(int(page), r["box"], r["label"]) for r in page_regions(page, info)]
        assert len(keys) == len(set(keys)), page


def test_source_parsing():
    assert _source({"source_url": "https://comix.to/title/5zy1m-the-secret/5624910-chapter-15"}) == (
        "https://comix.to/title/5zy1m-the-secret/5624910-chapter-15", "comix.to", "5zy1m-the-secret")
    assert _source({"source_url": "upload: images_toonz_20261202.zip (toonz.to)"}) == (None, "toonz.to", None)
    assert _source({}) == (None, None, None)


def test_redact(monkeypatch):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "super-secret-value-123")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:p4ssw0rd-xyz@host/db")
    msg = config.redact("err super-secret-value-123 at postgresql://user:p4ssw0rd-xyz@host/db")
    assert "super-secret-value-123" not in msg and "p4ssw0rd-xyz" not in msg


def test_redact_presigned_url():
    u = ("HTTPError 403 for https://s3.x/b/k.webp?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKID%2F2026"
         "&X-Amz-Date=20261202T000000Z&X-Amz-Expires=600&X-Amz-Signature=abcdef0123456789 end")
    r = config.redact(u)
    assert "abcdef0123456789" not in r and "AKID%2F2026" not in r
    assert "X-Amz-Signature=***" in r and r.endswith(" end")


def test_settings_repr_has_no_secret(monkeypatch):
    for k, v in {"DATABASE_URL": "postgresql://u:pw123456@h/d", "AWS_ENDPOINT_URL_S3": "https://s3",
                 "AWS_ACCESS_KEY_ID": "AKIDEXAMPLE1", "AWS_SECRET_ACCESS_KEY": "secretexample1"}.items():
        monkeypatch.setenv(k, v)
    r = repr(config.settings())
    assert "pw123456" not in r and "secretexample1" not in r and "AKIDEXAMPLE1" not in r


@pytest.mark.skipif(not (LEGACY_LIB / SERIES / "ch-016" / "det.json").exists(), reason="library lama tidak ada")
@pytest.mark.parametrize("ch", ["ch-015", "ch-016"])
def test_page_regions_identical_to_legacy(ch):
    """D6: urutan & ID prompt harus sama persis dengan legacy/collector/glm_stage.py."""
    sys.path.insert(0, str(ROOT / "legacy" / "collector"))
    import glm_stage  # noqa: E402

    det = json.loads((LEGACY_LIB / SERIES / ch / "det.json").read_text(encoding="utf-8"))
    for page, info in det.items():
        assert page_regions(page, info) == glm_stage.page_regions(page, info)
    cache = json.loads((LEGACY_LIB / SERIES / ch / "glm_cache.json").read_text(encoding="utf-8"))
    ids = {r["id"] for p, info in det.items() for r in page_regions(p, info)}
    assert set(cache) <= ids  # setiap entri cache lama punya region pasangannya


def test_colab_backend_writes_script(tmp_path, monkeypatch):
    from pt.detect.backends import ColabBackend, get_backend

    monkeypatch.setenv("PT_DATA_DIR", str(tmp_path))
    b = ColabBackend()
    assert b.push("print('halo')") is None
    assert (tmp_path / "colab" / "colab_run.py").read_text(encoding="utf-8") == "print('halo')"
    assert b.status() == ("running", "") and "colab_run.py" in b.describe()
    with pytest.raises(ValueError):
        get_backend("gpu-lain")


def test_engine_config_location(monkeypatch, tmp_path):
    f = tmp_path / "e.json"
    f.write_text('{"reasoning": "low"}', encoding="utf-8")
    monkeypatch.setenv("PT_ENGINE_CONFIG", str(f))
    assert config.engine_options() == {"reasoning": "low"}
    monkeypatch.delenv("PT_ENGINE_CONFIG")
    assert config.engine_config_path().parts[-2:] == ("config", "engine.json")


def test_mcp_tools_registered():
    import asyncio

    from pt import mcp_server

    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert {"add_chapters", "import_chapter", "status", "retry", "verify_site", "library", "glossary_get",
            "glossary_set", "worker_control"} <= names
