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

import contextlib  # noqa: E402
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
def kaggle_submit(chapters: list[str] | None = None, translator: str = "vlm") -> dict:
    """Terjemahkan chapter di GPU Kaggle. chapters: daftar "<judul>/ch-015"; kosong = semua berstatus collected.
    translator: "vlm" (default; SEA-LION membaca gambar balon + menerjemahkan), "llm" (Qwen2.5-7B teks OCR),
    atau "nllb" (cepat, kualitas rendah). Glosarium per judul: library/<judul>/glossary.json.
    Setelah ini panggil kaggle_check."""
    importlib.reload(core)
    import kaggle_job
    importlib.reload(kaggle_job)
    try:
        with contextlib.redirect_stdout(sys.stderr):  # jaga stdout untuk protokol MCP
            return kaggle_job.submit(chapters, translator)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


@mcp.tool()
def kaggle_check() -> dict:
    """Cek job Kaggle. Bila selesai: hasil diunduh ke library (id/, translations.json, PDF di _baca) dan status -> translated."""
    importlib.reload(core)
    import kaggle_job
    importlib.reload(kaggle_job)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            return kaggle_job.check()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


@mcp.tool()
def kaggle_account() -> dict:
    """Cek apakah login Kaggle (token dari .env) berhasil dan akun mana yang dipakai."""
    import kaggle_job
    importlib.reload(kaggle_job)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            return kaggle_job.account()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


@mcp.tool()
def glm_compare(chapter: str, pages: list[str], models: list[dict]) -> dict:
    """Bandingkan beberapa model GLM/VLM pada halaman yang sama (butuh det.json & clean/ dari Kaggle).
    chapter: "<judul>/ch-015"; pages: ["003","011"]; models: [{"provider":"neon","model":"glm-5-3-flash"}, ...].
    Provider: neon | openrouter | zai. Hasil: <chapter>/compare/<provider-model>/NNN.webp. Cek dengan glm_status."""
    import glm_jobs
    importlib.reload(glm_jobs)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            return glm_jobs.compare(chapter, pages, models)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


@mcp.tool()
def glm_run(chapter: str, provider: str | None = None, model: str | None = None) -> dict:
    """Jalankan (ulang) tahap GLM untuk satu chapter dengan provider/model tertentu -> id/, translations.json, PDF.
    Tanpa provider/model: pakai collector/config.json. Cek dengan glm_status."""
    import glm_jobs
    importlib.reload(glm_jobs)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            return glm_jobs.run(chapter, provider, model)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


@mcp.tool()
def glm_status() -> dict:
    """Status pekerjaan glm_compare / glm_run terakhir (progres, log, hasil, perkiraan biaya)."""
    import glm_jobs
    importlib.reload(glm_jobs)
    return glm_jobs.status()


@mcp.tool()
def library_location() -> dict:
    """Lokasi folder library dan profil browser di PC."""
    return {"library_dir": str(core.LIBRARY_DIR), "browser_profile_dir": str(core.PROFILE_DIR)}


if __name__ == "__main__":
    mcp.run()
