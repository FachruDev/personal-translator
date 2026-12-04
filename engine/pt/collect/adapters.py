"""Adapter per situs (docs/worker-design.md §2; brief §6.1).

Adapter menentukan cara mengenali situs, menebak seri/chapter, dan memilih gambar halaman dari semua <img>
yang tercatat saat scroll. Situs tanpa adapter khusus memakai `GenericAdapter` (heuristik collector lama).
Kasus khusus berikutnya (gambar di <canvas>, potongan teracak, satu gambar per halaman) cukup menambah kelas
baru dan mendaftarkannya di ADAPTERS.
"""

from __future__ import annotations

import re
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
    # potongan path yang wajib ada di URL gambar halaman; tuple = salah satu cukup (situs yang ganti server gambar)
    img_must_contain: str | tuple[str, ...] | None = None

    def match(self, url: str) -> bool:
        return host_matches(url, self.domains)

    def parse(self, url: str) -> ChapterRef:
        return parse_chapter_url(url)

    def select_images(self, images: list[dict]) -> list[str]:
        """Pilih URL gambar halaman komik dari daftar <img> (urutan DOM dipertahankan, tanpa duplikat)."""
        must = self.img_must_contain
        musts = (must,) if isinstance(must, str) else (must or ())
        out: list[str] = []
        seen: set[str] = set()
        for img in images:
            src = img.get("src") or ""
            if not src.startswith("http") or src in seen:
                continue
            if musts:
                if not any(m in src for m in musts):
                    continue
            else:
                if any(b in src.lower() for b in URL_BLOCKLIST):
                    continue
                if max(img.get("w") or 0, img.get("h") or 0) < MIN_SIZE:
                    continue
            seen.add(src)
            out.append(src)
        return out

    def check_sequence(self, urls: list[str]) -> str | None:
        """Situs yang menomori gambar berurutan: alasan bila ada nomor yang hilang (gambar tidak termuat)."""
        return None


class ComixAdapter(BaseAdapter):
    """comix.to: gambar halaman di host berganti-ganti (*.site/hi/...), reader men-scroll kontainer dalam."""

    name = "comix"
    domains = ("comix.to", "comix.ws")
    img_must_contain = "/hi/"


class MgekoAdapter(BaseAdapter):
    """mgeko.cc: halaman di imgsrv5.com/mg1/fastcdn/cdn_mangaraw/<seri>/chapter-N/<i>.jpg; chapter baru (Des 2026,
    mulai sekitar ch 129 seri ini) di imgsrv5.com/sv2/comic/<seri>/chapter-N/<i>.jpg. Logo situs, banner "credits"
    (imgsrv5.com/credits-mgeko.png) dan gambar iklan ikut ber-ukuran besar, jadi harus disaring per path."""

    name = "mgeko"
    domains = ("mgeko.cc", "mgeko.com")
    img_must_contain = ("/cdn_mangaraw/", "/sv2/comic/")

    def check_sequence(self, urls: list[str]) -> str | None:
        nums = [m and int(m.group(1)) for m in (re.search(r"/(\d+)\.\w+(?:\?.*)?$", u) for u in urls)]
        if None in nums:
            return None  # pola nama berkas lain: tidak bisa diperiksa
        expected = list(range(nums[0], nums[0] + len(nums)))
        if nums != expected:
            missing = sorted(set(expected) - set(nums))[:10]
            return f"nomor gambar tidak berurutan (hilang: {missing or '-'}, urutan: {nums[:5]}...)"
        return None


class ComizyAdapter(BaseAdapter):
    """comizy.io: halaman chapter berupa strip panjang (±690x14000) di x<N>.cmzcdn.org/e/<id>.webp. Di bawah reader
    ada sampul seri lain (rx.comizy.io/covers/...) yang ikut ber-ukuran besar, jadi disaring per host gambar.
    Nama berkas berupa kode acak, jadi urutan tidak bisa diperiksa (dipakai urutan DOM, sama dengan reader)."""

    name = "comizy"
    domains = ("comizy.io",)
    img_must_contain = ".cmzcdn.org/"


class GenericAdapter(BaseAdapter):
    name = "generic"

    def match(self, url: str) -> bool:
        return True


ADAPTERS: list[BaseAdapter] = [ComixAdapter(), MgekoAdapter(), ComizyAdapter()]
GENERIC = GenericAdapter()


def adapter_for(url: str) -> BaseAdapter:
    for a in ADAPTERS:
        if a.match(url):
            return a
    return GENERIC
