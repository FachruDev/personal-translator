"""Tebak (seri, nomor chapter) dari URL. Disalin dari collector/core.py tanpa perubahan perilaku."""

from __future__ import annotations

import ipaddress
import re
import socket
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


def _slug_before_chapter(segment: str) -> str | None:
    """"<judul>-chapter-16-eng-li" -> "<judul>" (mis. mgeko.cc). Awalan angka/hash pendek bukan judul."""
    m = re.match(r"(.+?)[-_]chapter[-_]?\d", segment, re.I)
    if m and re.search(r"[a-z]{3}", m.group(1), re.I) and "-" in m.group(1):
        return m.group(1)
    return None


def source_slug(url: str) -> str | None:
    """Segmen seri apa adanya dari URL (mis. "5zy1m-the-secret-..."), untuk tabel series_sources."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) >= 2 and parts[0] in SERIES_PATH_PREFIXES:
        return parts[1]
    for i, p in enumerate(parts):
        if "chapter" in p.lower():
            if slug := _slug_before_chapter(p):
                return slug
            if i > 0:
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
        # judul di segmen chapter itu sendiri (mgeko: /reader/en/<judul>-chapter-16-eng-li/),
        # selain itu segmen sebelum segmen yang berisi "chapter"
        for i, p in enumerate(parts):
            if "chapter" in p.lower():
                series = _slug_before_chapter(p) or (parts[i - 1] if i > 0 else None)
                if series:
                    break
    if not series or not chapter:
        raise ValueError(
            f"Tidak bisa menebak judul/chapter dari URL: {url}. Isi parameter series dan chapter secara manual."
        )
    return ChapterRef(series=slugify(series), chapter=chapter)


LOCAL_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".intranet", ".corp")


class UnsafeUrl(ValueError):
    """URL tidak boleh dibuka browser engine (bukan situs internet publik)."""


def assert_public_http_url(url: str, resolve: bool = True) -> str:
    """Tolak URL yang mengarah ke jaringan lokal/PC sendiri (audit web M3: SSRF lewat browser engine).

    Wajib http/https, host berupa nama domain (bukan IP literal), bukan localhost/.local/dll., port standar, dan
    (bila `resolve`) semua alamat DNS-nya harus alamat internet publik. Mengembalikan hostname.
    """
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise UnsafeUrl(f"bukan URL http(s): {url[:120]}")
    host = u.hostname.lower().rstrip(".")
    if u.username or u.password:
        raise UnsafeUrl("URL dengan kredensial tidak diizinkan")
    try:
        ipaddress.ip_address(host)
        raise UnsafeUrl("alamat IP langsung tidak diizinkan; pakai nama domain situs")
    except ValueError as e:
        if isinstance(e, UnsafeUrl):
            raise
    if host == "localhost" or host.endswith(LOCAL_SUFFIXES) or "." not in host:
        raise UnsafeUrl(f"host lokal tidak diizinkan: {host}")
    if u.port not in (None, 80, 443):
        raise UnsafeUrl("port non-standar tidak diizinkan")
    if resolve:
        try:
            infos = socket.getaddrinfo(host, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        except OSError:
            raise UnsafeUrl(f"domain tidak bisa di-resolve: {host}") from None
        for info in infos:
            addr = ipaddress.ip_address(info[4][0])
            if not addr.is_global:
                raise UnsafeUrl(f"{host} mengarah ke alamat non-publik")
    return host
