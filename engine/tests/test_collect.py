"""pt.collect harus memilih gambar & menebak URL persis seperti legacy/collector/core.py."""

import sys
from pathlib import Path

import pytest

from pt.collect.adapters import ComixAdapter, GenericAdapter, adapter_for
from pt.collect.urls import parse_chapter_url, source_slug

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "legacy" / "collector"))
import core as legacy  # noqa: E402

URLS = [
    "https://comix.to/title/5zy1m-the-secret-of-the-partner-next-to-you/5624910-chapter-15",
    "https://toonz.to/manhwa/the-secret-of-the-partner-next-to-you/chapter/15",
    "https://example.com/read/some-series/chapter-15.5",
    "https://example.com/manga/abc123-solo-leveling/chapter_7",
]

IMAGES = [
    {"src": "https://8pl.brianjournal.site/hi/a/001.webp", "w": 1080, "h": 1600},
    {"src": "https://8pl.mattspace.site/hi/a/002.webp", "w": 1080, "h": 960},
    {"src": "https://8pl.brianjournal.site/hi/a/001.webp", "w": 1080, "h": 1600},  # duplikat
    {"src": "https://cdn.site/assets/banner-top.jpg", "w": 1200, "h": 300},
    {"src": "https://cdn.site/pages/003.jpg", "w": 800, "h": 1200},
    {"src": "https://cdn.site/pages/thumb.jpg", "w": 200, "h": 300},
    {"src": "data:image/png;base64,xxx", "w": 1000, "h": 1000},
    {"src": "https://cdn.site/logo.png", "w": 500, "h": 500},
    {"src": "", "w": 0, "h": 0},
]


@pytest.mark.parametrize("url", URLS)
def test_parse_chapter_url_same_as_legacy(url):
    a, b = parse_chapter_url(url), legacy.parse_chapter_url(url)
    assert (a.series, a.chapter, a.folder_name) == (b.series, b.chapter, b.folder_name)


def test_parse_title_inside_chapter_segment():
    from pt.collect.urls import source_slug

    u = "https://www.mgeko.cc/reader/en/the-secret-of-the-partner-next-to-you-chapter-16-eng-li/"
    ref = parse_chapter_url(u)
    assert (ref.series, ref.chapter) == ("the-secret-of-the-partner-next-to-you", "16")
    assert source_slug(u) == "the-secret-of-the-partner-next-to-you"


def test_parse_chapter_url_error():
    with pytest.raises(ValueError):
        parse_chapter_url("https://example.com/no-chapter-here")


def test_adapter_routing():
    assert isinstance(adapter_for(URLS[0]), ComixAdapter)
    assert isinstance(adapter_for("https://sub.comix.ws/x/y-chapter-1"), ComixAdapter)
    assert isinstance(adapter_for(URLS[1]), GenericAdapter)
    assert isinstance(adapter_for("https://notcomix.to.evil.com/a/chapter-1"), GenericAdapter)


def test_mgeko_adapter_keeps_only_chapter_images():
    from pt.collect.adapters import MgekoAdapter

    u = "https://www.mgeko.cc/reader/en/the-secret-of-the-partner-next-to-you-chapter-17-eng-li/"
    a = adapter_for(u)
    assert isinstance(a, MgekoAdapter)
    page = "https://imgsrv5.com/mg1/fastcdn/cdn_mangaraw/the-secret-of-the-partner-next-to-you/chapter-17/{}.jpg"
    imgs = [{"src": "https://www.mgeko.cc/static/img/logo_200x200.png", "w": 410, "h": 409},
            {"src": page.format(0), "w": 10000, "h": 1500}, {"src": page.format(1), "w": 3600, "h": 1500},
            {"src": "https://imgsrv5.com/credits-mgeko.png", "w": 968, "h": 540},
            {"src": "https://imgsrv5.com/media/1000032975.jpg", "w": 1080, "h": 843}]
    assert a.select_images(imgs) == [page.format(0), page.format(1)]


def test_mgeko_adapter_accepts_new_image_server():
    """Des 2026: chapter baru mgeko (mis. ch 129+) memakai imgsrv5.com/sv2/comic/... alih-alih cdn_mangaraw."""
    a = adapter_for("https://www.mgeko.cc/reader/en/the-secret-of-the-partner-next-to-you-chapter-129-eng-li/")
    page = "https://imgsrv5.com/sv2/comic/the-secret-of-the-partner-next-to-you/chapter-129/{}.jpg"
    imgs = [{"src": "https://imp9.pubadx.one/ad?z=9650", "w": 1, "h": 1},
            {"src": "https://www.mgeko.cc/static/img/logo_200x200.png", "w": 410, "h": 409},
            *({"src": page.format(i), "w": 800, "h": 8000} for i in range(14)),
            {"src": "https://imgsrv5.com/credits-mgeko.png", "w": 968, "h": 540},
            {"src": "https://www.mgeko.cc/static/comments/reactions/like.webp", "w": 160, "h": 160}]
    urls = a.select_images(imgs)
    assert urls == [page.format(i) for i in range(14)]
    assert a.check_sequence(urls) is None


def test_comizy_adapter_keeps_strips_drops_covers():
    from pt.collect.adapters import ComizyAdapter
    from pt.collect.urls import parse_chapter_url

    u = "https://comizy.io/lucky-mia/chapter-1"
    a = adapter_for(u)
    assert isinstance(a, ComizyAdapter)
    ref = parse_chapter_url(u)
    assert (ref.series, ref.chapter) == ("lucky-mia", "1")
    strips = [f"https://x{i}.cmzcdn.org/e/E0APUVBMBQACVk1WUgsBVlBUVR{i}.webp" for i in range(1, 14)]
    imgs = [*({"src": s, "w": 690, "h": 14000} for s in strips),
            {"src": "https://rx.comizy.io/covers/77495cc27317.webp", "w": 400, "h": 600},
            {"src": "https://rx.comizy.io/covers/548b2afb9b96.webp", "w": 512, "h": 768}]
    assert a.select_images(imgs) == strips


@pytest.mark.parametrize("url", URLS)
def test_select_images_same_as_legacy(url):
    assert adapter_for(url).select_images(IMAGES) == legacy.select_page_images(IMAGES, legacy.rule_for(url))


def test_challenge_detection():
    from pt.collect.browser import looks_like_challenge

    req = URLS[0]
    # comix.to Des 2026: dialihkan ke /@waf/challenge dengan judul "Security check"
    assert looks_like_challenge("Security check", "https://comix.to/@waf/challenge?return=%2Ftitle%2Fx", req)
    assert looks_like_challenge("", "https://comix.to/@waf/challenge?return=%2Ftitle%2Fx", req)
    assert looks_like_challenge("Just a moment...", req, req)
    assert not looks_like_challenge("The Secret of the Partner Next to You · Ch.15", req, req)
    # judul seri yang mengandung kata challenge, tanpa pengalihan -> bukan halaman verifikasi
    s = "https://example.com/manga/challenge-accepted/chapter-1"
    assert not looks_like_challenge("Challenge Accepted Ch.1", s, s)


def test_source_slug():
    assert source_slug(URLS[0]) == "5zy1m-the-secret-of-the-partner-next-to-you"
    assert source_slug(URLS[1]) == "the-secret-of-the-partner-next-to-you"


@pytest.mark.parametrize("url", [
    "http://localhost:3000/manga/x/chapter-1",
    "http://127.0.0.1/manga/x/chapter-1",
    "http://192.168.1.1/admin",
    "http://[::1]/chapter-1",
    "http://router.lan/chapter-1",
    "http://printer.local/chapter-1",
    "http://intranet/chapter-1",
    "https://comix.to:8443/title/x/chapter-1",
    "https://user:pass@comix.to/title/x/chapter-1",
    "ftp://comix.to/x/chapter-1",
    "file:///C:/Windows/chapter-1",
])
def test_unsafe_urls_rejected(url):
    from pt.collect.urls import UnsafeUrl, assert_public_http_url

    with pytest.raises(UnsafeUrl):
        assert_public_http_url(url, resolve=False)


def test_public_url_accepted_and_private_dns_rejected(monkeypatch):
    import socket

    from pt.collect.urls import UnsafeUrl, assert_public_http_url

    assert assert_public_http_url("https://comix.to/title/x/chapter-1", resolve=False) == "comix.to"
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("10.0.0.5", 443))])
    with pytest.raises(UnsafeUrl):  # nama domain publik yang di-resolve ke IP lokal (DNS rebinding sederhana)
        assert_public_http_url("https://jahat.example.com/chapter-1")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("104.21.1.1", 443))])
    assert assert_public_http_url("https://comix.to/title/x/chapter-1") == "comix.to"
