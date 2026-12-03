"""Buka halaman chapter di Chromium (profil tersimpan), scroll sampai habis, unduh gambar halaman ke memori.

Logika disalin dari collector/core.py (scroll kontainer terbesar, catat <img> di setiap langkah, unduh lewat
request context browser + Referer, cadangan fetch() di halaman). Bedanya: hasil dikembalikan sebagai bytes,
bukan ditulis ke folder library — penyimpanan diurus pipeline (Object Storage).
"""

from __future__ import annotations

import asyncio
import base64
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import config
from .adapters import BaseAdapter, adapter_for

CHALLENGE_TITLES = ("just a moment", "attention required", "performing security verification", "security check",
                    "verify you are human", "verify you're human")
CHALLENGE_URL_PARTS = ("/challenge", "/cdn-cgi/challenge", "captcha")  # comix.to (Des 2026): /@waf/challenge?return=...
EXT_BY_TYPE = {
    "image/webp": ".webp",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/avif": ".avif",
    "image/gif": ".gif",
}


def profile_dir() -> Path:
    return Path(config.env("BROWSER_PROFILE_DIR") or (config.data_dir() / "browser-profile")).expanduser()


class ChallengeError(RuntimeError):
    """Halaman ditahan Cloudflare / verifikasi anti-bot."""


@dataclass
class Page:
    index: int
    data: bytes
    content_type: str
    src: str

    @property
    def ext(self) -> str:
        return EXT_BY_TYPE.get(self.content_type.split(";")[0].strip().lower(), ".jpg")


@dataclass
class CollectResult:
    url: str
    adapter: str
    series_title: str
    pages: list[Page] = field(default_factory=list)
    seconds: float = 0.0


# Scroll sampai habis lalu kembalikan semua <img> yang pernah terlihat, urut sesuai kemunculan.
# Banyak reader men-scroll kontainer di dalam halaman (mis. comix.to: main.rpage-main), bukan window,
# jadi kontainer scroll terbesar dicari otomatis. Gambar dicatat di setiap langkah agar reader yang
# membuang gambar lama (virtualized) tetap terambil semua.
SCROLL_COLLECT_JS = """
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

FETCH_IN_PAGE_JS = """async (u) => { const r = await fetch(u); if (!r.ok) throw new Error('HTTP ' + r.status);
   const b = await r.blob(); const buf = new Uint8Array(await b.arrayBuffer());
   let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000));
   return [btoa(s), b.type]; }"""


def looks_like_challenge(title: str, url: str, requested: str = "") -> bool:
    """Judul halaman verifikasi, atau dialihkan ke URL verifikasi. Pola URL hanya dihitung bila halaman
    dialihkan dari URL yang diminta (judul seri seperti "challenge-..." tidak ikut terdeteksi)."""
    from urllib.parse import urlparse

    title, url = (title or "").lower(), (url or "").lower()
    if any(t in title for t in CHALLENGE_TITLES):
        return True
    redirected = urlparse(url).path != urlparse((requested or "").lower()).path
    return redirected and any(u in url for u in CHALLENGE_URL_PARTS)


async def _is_challenge(page, requested: str = "") -> bool:
    try:
        title = await page.title()
    except Exception:  # noqa: BLE001
        return False
    return looks_like_challenge(title, page.url, requested)


MAX_IMAGE_BYTES = 40_000_000  # situs pihak ketiga tidak tepercaya: tolak "gambar" raksasa (halaman asli ±0,1–1 MB)


class ImageTooLarge(RuntimeError):
    pass


def _check_size(data: bytes, src: str) -> bytes:
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageTooLarge(f"Gambar terlalu besar ({len(data) / 1e6:.0f} MB): {src}")
    return data


async def _download(ctx, page, src: str, referer: str, retries: int = 3) -> tuple[bytes, str]:
    """Unduh lewat request context browser (cookie ikut). Cadangan: fetch() di dalam halaman."""
    last_err = None
    for attempt in range(retries):
        try:
            resp = await ctx.request.get(src, headers={"Referer": referer}, timeout=60_000)
            if resp.ok:
                return _check_size(await resp.body(), src), resp.headers.get("content-type", "")
            last_err = f"HTTP {resp.status}"
        except ImageTooLarge:
            raise
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
        try:
            b64, ctype = await page.evaluate(FETCH_IN_PAGE_JS, src)
            return _check_size(base64.b64decode(b64), src), ctype
        except ImageTooLarge:
            raise
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
        await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Gagal mengunduh {src}: {last_err}")


async def _download_checked(ctx, page, src: str, referer: str, shown, idx: int, log, tries: int = 3):
    """Unduh lalu pastikan gambar utuh (dekode penuh + ukuran sama dengan yang tampil). Rusak -> unduh ulang."""
    from .integrity import check_image

    bad = None
    for attempt in range(tries):
        data, ctype = await _download(ctx, page, src, referer=referer)
        bad = await asyncio.to_thread(check_image, data, shown)
        if not bad:
            return data, ctype
        log(f"gambar {idx} rusak ({bad}), unduh ulang {attempt + 1}/{tries - 1}" if attempt < tries - 1 else
            f"gambar {idx} masih rusak: {bad}")
        await asyncio.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Gambar {idx} rusak setelah {tries}x unduh ({bad}): {src}")


def _launch_options() -> dict:
    extra = {}
    if config.env("BROWSER_EXECUTABLE"):
        extra["executable_path"] = config.env("BROWSER_EXECUTABLE")
    elif config.env("BROWSER_CHANNEL"):  # mis. "chrome" atau "msedge" = pakai browser yang sudah terpasang
        extra["channel"] = config.env("BROWSER_CHANNEL")
    return extra


async def collect_async(url: str, adapter: BaseAdapter | None = None, show_browser: bool = False,
                        challenge_wait_s: int = 180, log: Callable[[str], None] = print,
                        profile: Path | None = None) -> CollectResult:
    """profile: folder profil Chromium (slot collect paralel, lihat profiles.py); bawaan = profil utama."""
    from playwright.async_api import async_playwright

    adapter = adapter or adapter_for(url)
    pdir = profile or profile_dir()
    pdir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            str(pdir), headless=not show_browser, **_launch_options(),
            viewport={"width": 1080, "height": 1600},
            args=["--disable-blink-features=AutomationControlled"],
        )
        try:
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            log(f"Membuka {url} (adapter {adapter.name})")
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            if await _is_challenge(page, url):
                if not show_browser:
                    raise ChallengeError(
                        "Halaman ditahan verifikasi anti-bot (Cloudflare). Ulangi dengan browser tampil, "
                        "lalu klik verifikasi di jendela browser yang muncul. Setelah itu cookie tersimpan.")
                log(f"Menunggu verifikasi manual maks {challenge_wait_s} detik...")
                deadline = time.time() + challenge_wait_s
                while await _is_challenge(page, url):
                    if time.time() > deadline:
                        raise ChallengeError("Verifikasi tidak diselesaikan tepat waktu.")
                    await asyncio.sleep(2)
            try:
                await page.wait_for_load_state("networkidle", timeout=20_000)
            except Exception:  # noqa: BLE001
                pass
            title = await page.evaluate("() => (document.title || '').split('·')[0].split('|')[0].trim()")
            images = await page.evaluate(SCROLL_COLLECT_JS, {"maxRounds": 800, "pauseMs": 350})
            urls = adapter.select_images(images)
            if not urls:
                raise RuntimeError("Tidak ada gambar halaman komik yang terdeteksi. Situs mungkin perlu adapter khusus.")
            gap = adapter.check_sequence(urls)
            if gap:
                raise RuntimeError(f"Daftar gambar chapter tidak lengkap: {gap}")
            shown = {i["src"]: (i.get("w") or 0, i.get("h") or 0) for i in images}
            log(f"{len(urls)} gambar terdeteksi, mengunduh...")
            result = CollectResult(url=url, adapter=adapter.name, series_title=title)
            for i, src in enumerate(urls, start=1):
                data, ctype = await _download_checked(ctx, page, src, url, shown.get(src), i, log)
                result.pages.append(Page(index=i, data=data, content_type=ctype, src=src))
        finally:
            await ctx.close()
    result.seconds = round(time.time() - t0, 1)
    log(f"Selesai: {len(result.pages)} halaman dalam {result.seconds} dtk")
    return result


def collect(url: str, **kw) -> CollectResult:
    """Versi sinkron dari `collect_async` (untuk worker/CLI). Tanpa `profile`: meminjam satu slot profil
    (profiles.acquire) sehingga beberapa thread worker bisa collect bersamaan."""
    if kw.get("profile") is not None or kw.get("show_browser"):
        # browser tampil = verifikasi manual: pakai profil utama agar cookie-nya ikut tersalin ke semua slot
        return asyncio.run(collect_async(url, **kw))
    from .profiles import acquire

    with acquire(log=kw.get("log") or print) as pdir:
        return asyncio.run(collect_async(url, **{**kw, "profile": pdir}))


async def _verify_async(url: str, wait_s: int, log) -> bool:
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            str(profile_dir()), headless=False, **_launch_options(), viewport={"width": 1080, "height": 1600},
            args=["--disable-blink-features=AutomationControlled"])
        try:
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            if not await _is_challenge(page, url):
                log("Tidak ada verifikasi; halaman sudah bisa dibuka.")
                return True
            log(f"Selesaikan verifikasi di jendela browser (maks {wait_s} dtk)...")
            deadline = time.time() + wait_s
            while time.time() < deadline:
                await asyncio.sleep(2)
                if not await _is_challenge(page, url):
                    await asyncio.sleep(3)  # beri waktu cookie tersimpan
                    log("Verifikasi berhasil; cookie tersimpan di profil browser.")
                    return True
            return False
        finally:
            await ctx.close()


def open_for_verification(url: str, wait_s: int = 300, log=print) -> bool:
    """Buka browser TAMPIL di URL; pemilik mengklik verifikasi anti-bot sendiri (tidak diselesaikan otomatis)."""
    return asyncio.run(_verify_async(url, wait_s, log))
