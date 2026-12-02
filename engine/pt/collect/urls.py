"""Tebak (seri, nomor chapter) dari URL. Disalin dari collector/core.py tanpa perubahan perilaku."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

SERIES_PATH_PREFIXES = ("title", "manga", "manhwa", "manhua", "comic", "series", "webtoon")


@dataclass
class ChapterRef:
    series: str
    chapter: str  # string agar bisa "15.5"

    @property
    def folder_name(self) -> str:
        main, _, frac = self.chapter.partition(".")
        return f"ch-{int(main):03d}" + (f".{frac}" if frac else "")


def slugify(text: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "untitled"


def source_slug(url: str) -> str | None:
    """Segmen seri apa adanya dari URL (mis. "5zy1m-the-secret-..."), untuk tabel series_sources."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) >= 2 and parts[0] in SERIES_PATH_PREFIXES:
        return parts[1]
    for i, p in enumerate(parts):
        if "chapter" in p.lower() and i > 0:
            return parts[i - 1]
    return None


def parse_chapter_url(url: str) -> ChapterRef:
    """Tebak (judul, nomor chapter) dari URL. Bisa ditimpa lewat parameter."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    chapter = None
    m = re.search(r"chapter[-_/]?(\d+(?:\.\d+)?)", url, re.I)
    if m:
        chapter = m.group(1)

    series = None
    # comix.to: /title/<hash>-<slug>/<id>-chapter-15
    if len(parts) >= 2 and parts[0] in SERIES_PATH_PREFIXES:
        series = parts[1]
        series = re.sub(r"^[a-z0-9]{4,6}-(?=[a-z])", "", series)  # buang prefix hash "5zy1m-"
    elif parts:
        # fallback: segmen sebelum segmen yang berisi "chapter"
        for i, p in enumerate(parts):
            if "chapter" in p.lower() and i > 0:
                series = parts[i - 1]
                break
    if not series or not chapter:
        raise ValueError(
            f"Tidak bisa menebak judul/chapter dari URL: {url}. Isi parameter series dan chapter secara manual."
        )
    return ChapterRef(series=slugify(series), chapter=chapter)
