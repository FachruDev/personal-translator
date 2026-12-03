"""Pemeriksaan keutuhan gambar hasil unduhan sebelum disimpan / dijahit.

Gambar yang terpotong di tengah unduhan, bukan gambar (halaman error HTML), atau ukurannya berbeda dari yang
ditampilkan browser dianggap rusak -> diunduh ulang; bila tetap rusak, collect gagal (dan diulang worker),
bukan diteruskan dengan halaman bolong.
"""

from __future__ import annotations

import io

from PIL import Image


def check_image(data: bytes, shown: tuple[int, int] | None = None) -> str | None:
    """None bila utuh; selain itu alasan singkat. `shown` = (naturalWidth, naturalHeight) dari browser."""
    if not data:
        return "kosong"
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()  # dekode penuh: berkas terpotong -> OSError "image file is truncated"
            size = im.size
    except Exception as e:  # noqa: BLE001
        return f"tidak bisa dibaca ({type(e).__name__})"
    if shown and all(shown) and size not in (tuple(shown), tuple(shown)[::-1]):  # [::-1]: orientasi EXIF
        return f"ukuran {size[0]}×{size[1]} berbeda dari yang tampil {shown[0]}×{shown[1]}"
    return None
