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


def test_parse_chapter_url_error():
    with pytest.raises(ValueError):
        parse_chapter_url("https://example.com/no-chapter-here")


def test_adapter_routing():
    assert isinstance(adapter_for(URLS[0]), ComixAdapter)
    assert isinstance(adapter_for("https://sub.comix.ws/x/y-chapter-1"), ComixAdapter)
    assert isinstance(adapter_for(URLS[1]), GenericAdapter)
    assert isinstance(adapter_for("https://notcomix.to.evil.com/a/chapter-1"), GenericAdapter)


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
