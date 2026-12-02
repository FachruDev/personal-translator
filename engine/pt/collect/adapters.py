"""Adapter per situs (docs/worker-design.md §2; brief §6.1).

Adapter menentukan cara mengenali situs, menebak seri/chapter, dan memilih gambar halaman dari semua <img>
yang tercatat saat scroll. Situs tanpa adapter khusus memakai `GenericAdapter` (heuristik collector lama).
Kasus khusus berikutnya (gambar di <canvas>, potongan teracak, satu gambar per halaman) cukup menambah kelas
baru dan mendaftarkannya di ADAPTERS.
"""

from __future__ import annotations

from urllib.parse import urlparse

from .urls import ChapterRef, parse_chapter_url

URL_BLOCKLIST = ("banner", "/assets/", "logo", "avatar", "icon", "favicon", "ads")
MIN_SIZE = 400  # px, lebar ATAU tinggi minimal agar dianggap halaman komik


def host_matches(url: str, domains: tuple[str, ...]) -> bool:
    host = urlparse(url).hostname or ""
    return any(host == d or host.endswith("." + d) for d in domains)


class BaseAdapter:
    name = "base"
    domains: tuple[str, ...] = ()
    img_must_contain: str | None = None

    def match(self, url: str) -> bool:
        return host_matches(url, self.domains)

    def parse(self, url: str) -> ChapterRef:
        return parse_chapter_url(url)

    def select_images(self, images: list[dict]) -> list[str]:
        """Pilih URL gambar halaman komik dari daftar <img> (urutan DOM dipertahankan, tanpa duplikat)."""
        must = self.img_must_contain
        out: list[str] = []
        seen: set[str] = set()
        for img in images:
            src = img.get("src") or ""
            if not src.startswith("http") or src in seen:
                continue
            if must:
                if must not in src:
                    continue
            else:
                if any(b in src.lower() for b in URL_BLOCKLIST):
                    continue
                if max(img.get("w") or 0, img.get("h") or 0) < MIN_SIZE:
                    continue
            seen.add(src)
            out.append(src)
        return out


class ComixAdapter(BaseAdapter):
    """comix.to: gambar halaman di host berganti-ganti (*.site/hi/...), reader men-scroll kontainer dalam."""

    name = "comix"
    domains = ("comix.to", "comix.ws")
    img_must_contain = "/hi/"


class GenericAdapter(BaseAdapter):
    name = "generic"

    def match(self, url: str) -> bool:
        return True


ADAPTERS: list[BaseAdapter] = [ComixAdapter()]
GENERIC = GenericAdapter()


def adapter_for(url: str) -> BaseAdapter:
    for a in ADAPTERS:
        if a.match(url):
            return a
    return GENERIC
