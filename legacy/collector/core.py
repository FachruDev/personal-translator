"""Collector inti: ambil semua gambar satu chapter dari halaman baca komik.

Cara kerja (sama seperti ekstensi image downloader, tapi otomatis):
1. Buka halaman chapter di Chromium (profil tersimpan, jadi cookie/Cloudflare ikut tersimpan).
2. Scroll berulang sampai jumlah gambar tidak bertambah lagi (lazy-load).
3. Ambil gambar halaman komik sesuai urutan di DOM (= urutan baca).
4. Unduh dengan cookie + Referer dari browser yang sama, simpan 001.webp, 002.webp, ...
5. Tulis manifest.json per chapter dan perbarui library.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
LIBRARY_DIR = Path(os.environ.get("LIBRARY_DIR", ROOT / "library")).expanduser()
PROFILE_DIR = Path(os.environ.get("BROWSER_PROFILE_DIR", ROOT / "collector" / ".browser-profile")).expanduser()

# Penyesuaian per situs. `img_must_contain`: potongan URL yang PASTI ada di gambar halaman komik.
SITE_RULES: dict[str, dict] = {
    "comix.to": {"img_must_contain": "/hi/"},
    "comix.ws": {"img_must_contain": "/hi/"},
}
DEFAULT_RULE = {"img_must_contain": None}
URL_BLOCKLIST = ("banner", "/assets/", "logo", "avatar", "icon", "favicon", "ads")
MIN_SIZE = 400  # px, lebar ATAU tinggi minimal agar dianggap halaman komik

CHALLENGE_TITLES = ("just a moment", "attention required", "performing security verification", "security check",
                    "verify you are human", "verify you're human")  # comix.to (Des 2026): "Security check"

EXT_BY_TYPE = {
    "image/webp": ".webp",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/avif": ".avif",
    "image/gif": ".gif",
}


class ChallengeError(RuntimeError):
    """Halaman ditahan Cloudflare / verifikasi anti-bot."""


@dataclass
class ChapterRef:
    series: str
    chapter: str  # string agar bisa "15.5"

    @property
    def folder_name(self) -> str:
        main, _, frac = self.chapter.partition(".")
        return f"ch-{int(main):03d}" + (f".{frac}" if frac else "")


# --------------------------------------------------------------------------- parsing

def slugify(text: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "untitled"


def parse_chapter_url(url: str) -> ChapterRef:
    """Tebak (judul, nomor chapter) dari URL. Bisa ditimpa lewat parameter."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    chapter = None
    m = re.search(r"chapter[-_/]?(\d+(?:\.\d+)?)", url, re.I)
    if m:
        chapter = m.group(1)

    series = None
    # comix.to: /title/<hash>-<slug>/<id>-chapter-15
    if len(parts) >= 2 and parts[0] in ("title", "manga", "manhwa", "manhua", "comic", "series", "webtoon"):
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


def rule_for(url: str) -> dict:
    host = urlparse(url).hostname or ""
    for domain, rule in SITE_RULES.items():
        if host == domain or host.endswith("." + domain):
            return rule
    return DEFAULT_RULE


def select_page_images(images: list[dict], rule: dict) -> list[str]:
    """Pilih URL gambar halaman komik dari daftar <img> (urutan DOM dipertahankan, tanpa duplikat)."""
    must = rule.get("img_must_contain")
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


# --------------------------------------------------------------------------- library index

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def update_library_index(ref: ChapterRef, manifest: dict, library_dir: Path = LIBRARY_DIR) -> None:
    index_path = library_dir / "library.json"
    index = _read_json(index_path, {"series": {}})
    s = index["series"].setdefault(ref.series, {"title": manifest.get("series_title") or ref.series, "chapters": {}})
    if manifest.get("series_title"):
        s["title"] = manifest["series_title"]
    s["chapters"][ref.chapter] = {
        "folder": ref.folder_name,
        "pages": manifest["page_count"],
        "status": manifest["status"],
        "updated_at": manifest["updated_at"],
    }
    s["updated_at"] = manifest["updated_at"]
    index["updated_at"] = manifest["updated_at"]
    _write_json(index_path, index)


def list_library(library_dir: Path = LIBRARY_DIR) -> dict:
    return _read_json(library_dir / "library.json", {"series": {}})


# --------------------------------------------------------------------------- browser

# Scroll sampai habis lalu kembalikan semua <img> yang pernah terlihat, urut sesuai kemunculan.
# Banyak reader men-scroll kontainer di dalam halaman (mis. comix.to: main.rpage-main), bukan window,
# jadi kontainer scroll terbesar dicari otomatis. Gambar dicatat di setiap langkah agar reader yang
# membuang gambar lama (virtualized) tetap terambil semua.
_SCROLL_COLLECT_JS = """
async ({maxRounds, pauseMs}) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const pickScroller = () => {
    let best = document.scrollingElement || document.documentElement, bestH = best.scrollHeight - best.clientHeight;
    for (const e of document.querySelectorAll('body *')) {
      const oy = getComputedStyle(e).overflowY;
      if (!/(auto|scroll|overlay)/.test(oy)) continue;
      const room = e.scrollHeight - e.clientHeight;
      if (room > bestH + 50) { best = e; bestH = room; }
    }
    return best;
  };
  const seen = new Map();
  const snap = () => { for (const i of document.querySelectorAll('img')) {
      const src = i.currentSrc || i.src || i.dataset.src || i.getAttribute('data-lazy-src') || '';
      if (!src) continue;
      const prev = seen.get(src);
      const w = Math.max(i.naturalWidth || 0, prev ? prev.w : 0), h = Math.max(i.naturalHeight || 0, prev ? prev.h : 0);
      if (!prev) seen.set(src, {src, w, h, order: seen.size}); else { prev.w = w; prev.h = h; }
  } };
  let sc = pickScroller(); let stable = 0, lastTop = -1, lastN = -1;
  snap();
  for (let i = 0; i < maxRounds && stable < 4; i++) {
    sc = pickScroller();
    const step = Math.max(400, Math.floor(sc.clientHeight * 0.85));
    sc.scrollBy(0, step);
    await sleep(pauseMs);
    snap();
    const atBottom = sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 5;
    if (atBottom && sc.scrollTop === lastTop && seen.size === lastN) stable++; else stable = 0;
    lastTop = sc.scrollTop; lastN = seen.size;
  }
  const imgs = [...document.querySelectorAll('img')];
  await Promise.all(imgs.map(i => i.complete ? null : new Promise(r => { i.onload = i.onerror = r; setTimeout(r, 8000); })));
  snap();
  return [...seen.values()].sort((a, b) => a.order - b.order);
}
"""


async def _is_challenge(page) -> bool:
    try:
        title = (await page.title()).lower()
    except Exception:
        return False
    return any(t in title for t in CHALLENGE_TITLES) or "/@waf/challenge" in (page.url or "").lower()


async def collect_chapter(
    url: str,
    series: str | None = None,
    chapter: str | None = None,
    show_browser: bool = False,
    overwrite: bool = False,
    challenge_wait_s: int = 180,
    log: Callable[[str], None] = print,
    library_dir: Path | None = None,
) -> dict:
    """Ambil semua gambar satu chapter. Mengembalikan manifest."""
    from playwright.async_api import async_playwright

    library_dir = library_dir or LIBRARY_DIR
    ref = parse_chapter_url(url) if not (series and chapter) else ChapterRef(slugify(series), str(chapter))
    if series:
        ref.series = slugify(series)
    if chapter:
        ref.chapter = str(chapter)

    ch_dir = library_dir / ref.series / ref.folder_name
    raw_dir = ch_dir / "raw"
    manifest_path = ch_dir / "manifest.json"
    existing = _read_json(manifest_path, None)
    if existing and existing.get("page_count") and not overwrite:
        log(f"Sudah ada: {ref.series} {ref.folder_name} ({existing['page_count']} halaman). Pakai overwrite=True untuk ambil ulang.")
        existing["skipped"] = True
        return existing

    rule = rule_for(url)
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    async with async_playwright() as pw:
        launch_extra = {}
        if os.environ.get("BROWSER_EXECUTABLE"):
            launch_extra["executable_path"] = os.environ["BROWSER_EXECUTABLE"]
        elif os.environ.get("BROWSER_CHANNEL"):  # mis. "chrome" atau "msedge" = pakai browser yang sudah terpasang
            launch_extra["channel"] = os.environ["BROWSER_CHANNEL"]
        ctx = await pw.chromium.launch_persistent_context(
            str(PROFILE_DIR),
            headless=not show_browser,
            **launch_extra,
            viewport={"width": 1080, "height": 1600},
            args=["--disable-blink-features=AutomationControlled"],
        )
        try:
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            log(f"Membuka {url}")
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)

            if await _is_challenge(page):
                if not show_browser:
                    raise ChallengeError(
                        "Halaman ditahan verifikasi anti-bot (Cloudflare). Ulangi dengan show_browser=True, "
                        "lalu klik verifikasi di jendela browser yang muncul. Setelah itu cookie tersimpan."
                    )
                log(f"Menunggu verifikasi manual maks {challenge_wait_s} detik...")
                deadline = time.time() + challenge_wait_s
                while await _is_challenge(page):
                    if time.time() > deadline:
                        raise ChallengeError("Verifikasi tidak diselesaikan tepat waktu.")
                    await asyncio.sleep(2)

            try:
                await page.wait_for_load_state("networkidle", timeout=20_000)
            except Exception:
                pass
            series_title = await page.evaluate("() => (document.title || '').split('·')[0].split('|')[0].trim()")

            images = await page.evaluate(_SCROLL_COLLECT_JS, {"maxRounds": 800, "pauseMs": 350})
            urls = select_page_images(images, rule)
            if not urls:
                raise RuntimeError("Tidak ada gambar halaman komik yang terdeteksi. Situs mungkin perlu aturan khusus di SITE_RULES.")
            log(f"{len(urls)} gambar terdeteksi, mengunduh...")

            raw_dir.mkdir(parents=True, exist_ok=True)
            pages = []
            for i, src in enumerate(urls, start=1):
                data, ctype = await _download(ctx, page, src, referer=url)
                ext = EXT_BY_TYPE.get(ctype.split(";")[0].strip().lower(), ".jpg")
                name = f"{i:03d}{ext}"
                (raw_dir / name).write_bytes(data)
                pages.append({"index": i, "file": f"raw/{name}", "bytes": len(data)})
        finally:
            await ctx.close()

    manifest = {
        "series": ref.series,
        "series_title": series_title or ref.series,
        "chapter": ref.chapter,
        "folder": ref.folder_name,
        "source_url": url,
        "page_count": len(pages),
        "pages": pages,
        "status": "collected",  # collected -> translating -> translated
        "collected_at": _now(),
        "updated_at": _now(),
        "seconds": round(time.time() - t0, 1),
    }
    _write_json(manifest_path, manifest)
    update_library_index(ref, manifest, library_dir)
    log(f"Selesai: {len(pages)} halaman -> {ch_dir}")
    return manifest


async def _download(ctx, page, src: str, referer: str, retries: int = 3) -> tuple[bytes, str]:
    """Unduh lewat request context browser (cookie ikut). Fallback: fetch() di dalam halaman."""
    last_err = None
    for attempt in range(retries):
        try:
            resp = await ctx.request.get(src, headers={"Referer": referer}, timeout=60_000)
            if resp.ok:
                return await resp.body(), resp.headers.get("content-type", "")
            last_err = f"HTTP {resp.status}"
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
        try:
            b64, ctype = await page.evaluate(
                """async (u) => { const r = await fetch(u); if (!r.ok) throw new Error('HTTP ' + r.status);
                   const b = await r.blob(); const buf = new Uint8Array(await b.arrayBuffer());
                   let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000));
                   return [btoa(s), b.type]; }""",
                src,
            )
            import base64

            return base64.b64decode(b64), ctype
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
        await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Gagal mengunduh {src}: {last_err}")
