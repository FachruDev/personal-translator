"""Server MCP `personal-translator` untuk Claude desktop (pengganti collector/server.py).

Lapisan tipis: setiap tool memanggil `pt.actions` / `pt.status` / `pt.worker` (logika sama dengan CLI `pt`).
stdout milik protokol MCP, jadi semua log diarahkan ke stderr. Pekerjaan berat berjalan di proses worker
terpisah (`pt worker`), yang dinyalakan otomatis bila belum berjalan.

Jalankan: <venv>\\Scripts\\python.exe -m pt.mcp_server
"""

from __future__ import annotations

import asyncio
import contextlib
import sys

from mcp.server.fastmcp import FastMCP

from . import actions, config
from . import status as status_mod
from . import worker

mcp = FastMCP("personal-translator")


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _safe(fn, *a, **kw) -> dict:
    try:
        with contextlib.redirect_stdout(sys.stderr):
            res = fn(*a, **kw)
        return res if isinstance(res, dict) else {"ok": True, "result": res}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": config.redact(f"{type(e).__name__}: {e}")}


def _ensure_worker() -> dict:
    with contextlib.redirect_stdout(sys.stderr):
        return worker.start_background()


@mcp.tool()
def add_chapters(urls: list[str], series: str | None = None, chapter: str | None = None, force: bool = False,
                 reasoning: str | None = None, gpu_mode: str | None = None, review: bool = False) -> dict:
    """Tambahkan satu atau banyak URL chapter komik (boleh dari situs berbeda). Semuanya diproses otomatis:
    ambil gambar -> deteksi & hapus teks (GPU Kaggle, satu batch) -> terjemah GLM -> koreksi -> terbit.
    series/chapter: isi manual hanya bila URL tidak bisa ditebak (satu URL saja). force=True: ulangi chapter yang
    sudah terbit. reasoning: mode berpikir GLM untuk chapter ini ("default", "medium", "low"); kosong = bawaan.
    gpu_mode: "auto" (Kaggle API, bisa antre lama) | "semi" (pemilik menempel kode sementara di notebook; kodenya
    muncul di tool `status`) | kosong = bawaan engine.json. review=True: berhenti setelah gambar terambil sampai
    diperiksa (lihat review_chapter). Pantau dengan tool `status`."""
    res = _safe(lambda: {"ok": True, "chapters": actions.add_urls(urls, series, chapter, force, reasoning,
                                                                  gpu=gpu_mode, review=review or None)})
    if res.get("ok"):
        res["worker"] = _ensure_worker()
    return res


@mcp.tool()
def import_chapter(path: str, series: str, chapter: str, title: str | None = None, site: str | None = None,
                   reasoning: str | None = None, gpu_mode: str | None = None, review: bool = False) -> dict:
    """Impor chapter dari folder atau .zip gambar di PC (untuk situs yang tidak bisa diambil otomatis), lalu
    lanjut otomatis ke deteksi, terjemah, dan terbit. Gambar diurutkan menurut nama (Page_2 sebelum Page_10);
    gambar kecil (thumbnail/ikon) dilewati. gpu_mode: "auto" | "semi" | kosong (lihat add_chapters).
    review=True: berhenti dulu sampai diperiksa (lihat review_chapter)."""
    res = _safe(actions.import_local, path, series, chapter, title=title, site=site, reasoning=reasoning,
                gpu=gpu_mode, review=review or None, log=_log)
    if res.get("chapter_id"):
        res["worker"] = _ensure_worker()
    return res


@mcp.tool()
def gpu_guard() -> dict:
    """Kode notebook penjaga GPU (mode semi), berlaku 12 jam: tempel SEKALI ke sel notebook Kaggle (GPU, Internet
    ON, private) atau Google Colab (T4) lalu Run. Sel itu jalan terus dan otomatis memproses setiap batch semi baru
    (tidak perlu menempel kode per batch). Hentikan sel untuk berhenti; setelah 12 jam ambil kode baru."""
    def run():
        from . import db
        from .detect import batch as gpu
        from .storage import Storage

        conn = db.connect()
        try:
            owner = db.owner_id(conn)
        finally:
            conn.close()
        return {"ok": True, "code": gpu.guard_code(Storage.from_settings(), owner), "valid_hours": 12}
    return _safe(run)


@mcp.tool()
def review_chapter(chapter: str, delete: list[int] | None = None, proceed: bool = True) -> dict:
    """Chapter "<seri>/<nomor>" yang menunggu diperiksa (status needs_review, dari opsi review=True): hapus
    halaman bernomor `delete` (nomor halaman; sisanya diberi nomor ulang), lalu bila proceed lanjut ke scan GPU."""
    res = _safe(actions.review, chapter, delete or [], proceed=proceed)
    if res.get("queued"):
        res["worker"] = _ensure_worker()
    return res


@mcp.tool()
def status(include_published: bool = False) -> dict:
    """Ringkasan: status tiap chapter, antrean job, batch GPU terakhir, kejadian/error terbaru, biaya.
    Bila ada batch mode semi yang menunggu, hasilnya memuat `gpu_code`: satu baris kode sementara untuk ditempel
    ke sel notebook Kaggle (GPU, Internet ON) lalu Run."""
    def run():
        s = status_mod.summary(include_published=include_published)
        return {"ok": True, "text": status_mod.render(s), "gpu_code": s.get("gpu_code"),
                "worker_running": worker.is_running()}
    return _safe(run)


@mcp.tool()
def retry(chapter: str, from_stage: str = "collect", reasoning: str | None = None, fresh: bool = False,
          gpu_mode: str | None = None) -> dict:
    """Ulangi chapter "<seri>/<nomor>" mulai dari tahap collect | detect | translate | publish.
    Untuk menerjemahkan ulang dengan mode berpikir lain: from_stage="translate", reasoning="low", fresh=True
    (fresh mengosongkan terjemahan lama; tanpa itu terjemahan di DB dipakai ulang).
    gpu_mode: "auto" | "semi" untuk deteksi ulang chapter ini (lihat add_chapters); kosong = tidak diubah."""
    res = _safe(actions.retry, chapter, from_stage, reasoning=reasoning, fresh=fresh, gpu=gpu_mode)
    if res.get("queued"):
        res["worker"] = _ensure_worker()
    return res


@mcp.tool()
async def verify_site(url: str) -> dict:
    """Situs meminta verifikasi anti-bot (status needs_verification): membuka jendela browser di PC; PEMILIK yang
    mengklik verifikasinya (maks 5 menit). Setelah lolos, chapter dari situs itu diulang otomatis."""
    # Playwright sync memakai event loop sendiri -> jalankan di thread terpisah, bukan di loop server MCP
    res = await asyncio.to_thread(_safe, actions.verify_site, url)
    if res.get("ok"):
        res["worker"] = _ensure_worker()
    return res


@mcp.tool()
def library() -> dict:
    """Daftar seri dan chapter beserta status dan jumlah halaman."""
    return _safe(lambda: {"ok": True, "series": actions.library()})


@mcp.tool()
def glossary_get(series: str) -> dict:
    """Glosarium seri (names, style, terms, notes, translate) yang dipakai GLM."""
    return _safe(lambda: {"ok": True, "glossary": actions.glossary_get(series)})


@mcp.tool()
def glossary_set(series: str, glossary: dict) -> dict:
    """Ganti glosarium seri. Kunci: names (list nama tokoh), style (gaya bahasa), terms (dict istilah tetap),
    notes (sinopsis), translate (list kategori yang diterjemahkan). Berlaku untuk chapter yang diterjemahkan
    setelah ini."""
    return _safe(actions.glossary_set, series, glossary)


@mcp.tool()
def worker_control(action: str = "start", lines: int = 40) -> dict:
    """action="start": nyalakan worker latar bila belum berjalan; "stop": hentikan dengan rapi;
    "log": baris terakhir log worker."""
    if action == "start":
        return _safe(_ensure_worker)
    if action == "stop":
        return _safe(lambda: {"ok": True, "stopped": worker.request_stop()})
    if action == "log":
        return {"ok": True, "running": worker.is_running(), "log": worker.tail_log(max(1, min(lines, 400)))}
    return {"ok": False, "error": "action harus 'start', 'stop', atau 'log'"}


if __name__ == "__main__":
    mcp.run()
