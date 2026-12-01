"""MCP server 'personal-translator' untuk Claude desktop.

Tool:
- collect_chapter(url, ...)   : ambil satu chapter
- collect_chapters(urls, ...) : ambil beberapa chapter berurutan
- list_library()              : lihat isi library (judul, chapter, status)
- library_location()          : lokasi folder library di PC

Jalankan manual untuk tes:  python collector/server.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import importlib  # noqa: E402

import core  # noqa: E402

mcp = FastMCP("personal-translator")


def _log(msg: str) -> None:
    # stdout dipakai protokol MCP, jadi log ke stderr
    print(msg, file=sys.stderr, flush=True)


def _summary(m: dict) -> dict:
    return {
        "series": m["series"],
        "series_title": m.get("series_title"),
        "chapter": m["chapter"],
        "pages": m["page_count"],
        "status": m["status"],
        "folder": str(core.LIBRARY_DIR / m["series"] / m["folder"]),
        "skipped_already_exists": bool(m.get("skipped")),
        "seconds": m.get("seconds"),
    }


@mcp.tool()
async def collect_chapter(
    url: str,
    series: str | None = None,
    chapter: str | None = None,
    show_browser: bool = False,
    overwrite: bool = False,
) -> dict:
    """Ambil semua gambar halaman dari satu URL chapter komik, simpan berurutan (001, 002, ...) ke library.

    series/chapter opsional (ditebak dari URL). show_browser=True menampilkan jendela browser,
    dipakai bila situs meminta verifikasi Cloudflare (user klik sekali, cookie tersimpan).
    overwrite=True untuk mengambil ulang chapter yang sudah ada.
    """
    importlib.reload(core)  # perubahan core.py langsung berlaku tanpa restart Claude desktop
    try:
        m = await core.collect_chapter(url, series, chapter, show_browser, overwrite, log=_log)
        return {"ok": True, **_summary(m)}
    except core.ChallengeError as e:
        return {"ok": False, "needs_verification": True, "error": str(e)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


@mcp.tool()
async def collect_chapters(urls: list[str], show_browser: bool = False, overwrite: bool = False) -> dict:
    """Ambil beberapa chapter berurutan. Berhenti kalau kena verifikasi Cloudflare."""
    results = []
    for u in urls:
        r = await collect_chapter(u, show_browser=show_browser, overwrite=overwrite)
        results.append({"url": u, **r})
        if r.get("needs_verification"):
            break
    ok = sum(1 for r in results if r.get("ok"))
    return {"done": ok, "total": len(urls), "results": results}


@mcp.tool()
def list_library() -> dict:
    """Daftar judul dan chapter di library beserta jumlah halaman dan status (collected/translated)."""
    importlib.reload(core)
    return core.list_library()


@mcp.tool()
def library_location() -> dict:
    """Lokasi folder library dan profil browser di PC."""
    return {"library_dir": str(core.LIBRARY_DIR), "browser_profile_dir": str(core.PROFILE_DIR)}


if __name__ == "__main__":
    mcp.run()
