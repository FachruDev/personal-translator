"""Perintah `pt` (init, db, add, worker, status, retry, verify, fetch, import-library, check).
Lihat docs/worker-design.md §9."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config


def cmd_init(a) -> int:
    from . import db

    missing = [n for n, ok in config.check_env().items() if not ok]
    if missing:
        print("Variabel .env belum ada:", ", ".join(missing))
    done = db.migrate()
    print("Migrasi:", ", ".join(done) if done else "sudah terbaru")
    with db.transaction() as conn:
        owner = db.ensure_owner(conn, config.settings().owner_email)
    print("Pemilik:", config.settings().owner_email, owner)
    return 0


def cmd_db(a) -> int:
    from . import db

    if a.action == "migrate":
        done = db.migrate()
        print("Migrasi:", ", ".join(done) if done else "sudah terbaru")
    else:
        conn = db.connect()
        try:
            applied = db.applied_migrations(conn)
            conn.commit()
        finally:
            conn.close()
        for f in db.migration_files():
            print(("✓ " if f.stem in applied else "· ") + f.stem)
    return 0


def cmd_import_library(a) -> int:
    from .legacy_import import import_library

    res = import_library(Path(a.dir), only=a.only or None)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    return 0


def cmd_check(a) -> int:
    from .check import check

    res = check(a.chapter, against=Path(a.against) if a.against else None)
    return 0 if res and all(r["ok"] for r in res) else 1


def cmd_fetch(a) -> int:
    """Ambil satu chapter ke folder lokal (uji adapter / verifikasi manual). Tidak menyentuh DB/storage."""
    import hashlib

    from .collect import ChallengeError, collect

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        r = collect(a.url, show_browser=a.show)
    except ChallengeError as e:
        print("PERLU VERIFIKASI:", e)
        print("Ulangi dengan --show, lalu klik verifikasi di jendela browser yang muncul.")
        return 2
    for p in r.pages:
        (out / f"{p.index:03d}{p.ext}").write_bytes(p.data)
    print(f"{len(r.pages)} halaman -> {out} ({r.seconds} dtk, adapter {r.adapter}, judul {r.series_title!r})")
    if a.compare:
        ref = sorted(x for x in Path(a.compare).iterdir() if x.is_file())
        same = sum(hashlib.sha256(p.data).digest() == hashlib.sha256(f.read_bytes()).digest()
                   for p, f in zip(r.pages, ref))
        print(f"Dibanding {a.compare}: {same}/{len(ref)} identik (jumlah halaman {len(r.pages)} vs {len(ref)})")
        return 0 if same == len(ref) == len(r.pages) else 1
    return 0


def cmd_add(a) -> int:
    from . import db
    from .pipeline import intake
    from .storage import Storage
    from .worker import wake

    conn = db.connect()
    try:
        if a.source:
            if not (a.series and a.chapter):
                print("--from butuh --series dan --chapter")
                return 2
            res = [intake.add_local(conn, Storage.from_settings(), Path(a.source), a.series, a.chapter,
                                    title=a.title, site=a.site)]
        else:
            if not a.urls:
                print("Isi URL chapter atau --from <folder/zip>")
                return 2
            if (a.series or a.chapter) and len(a.urls) > 1:
                print("--series/--chapter hanya untuk satu URL")
                return 2
            res = []
            for u in a.urls:
                try:
                    res.append(intake.add_url(conn, u, a.series, a.chapter, force=a.force))
                except Exception as e:  # noqa: BLE001  (satu URL salah tidak menghentikan yang lain)
                    res.append({"url": u, "error": config.redact(f"{type(e).__name__}: {e}")})
    finally:
        conn.close()
    for r in res:
        if r.get("error"):
            print(f"✗ {r['url']}: {r['error']}")
        else:
            print(f"{'✓' if r.get('queued') else '·'} {r.get('series')}/{r.get('chapter')} "
                  f"{'diantrekan' if r.get('queued') else r.get('note') or 'sudah ada di antrean'}")
    wake()
    if a.run:
        return cmd_worker(argparse.Namespace(once=True, idle_poll=600))
    return 0 if all(not r.get("error") for r in res) else 1


def cmd_worker(a) -> int:
    from .worker import Worker

    return Worker(once=a.once, idle_poll=a.idle_poll).run()


def cmd_status(a) -> int:
    from . import status

    print(status.render(status.summary(include_published=a.all)))
    return 0


def cmd_retry(a) -> int:
    from . import db, jobs
    from .pipeline.context import find_chapter
    from .worker import wake

    conn = db.connect()
    try:
        cid = find_chapter(conn, a.chapter)
        job = jobs.retry_chapter(conn, cid, db.owner_id(conn), a.stage)
    finally:
        conn.close()
    print(f"{a.chapter}: diantrekan ulang dari tahap {a.stage}" if job else f"{a.chapter}: sudah ada job aktif")
    wake()
    return 0


def cmd_verify(a) -> int:
    """Buka browser tampil agar pemilik menyelesaikan verifikasi, lalu ulangi chapter yang menunggu verifikasi."""
    from urllib.parse import urlparse

    from . import db, jobs
    from .collect.browser import open_for_verification
    from .worker import wake

    if not open_for_verification(a.url):
        print("Verifikasi belum selesai (waktu habis).")
        return 1
    host = urlparse(a.url).hostname
    conn = db.connect()
    try:
        owner = db.owner_id(conn)
        rows = conn.execute("SELECT id FROM chapters WHERE status = 'needs_verification' AND source_site = %s",
                            (host,)).fetchall()
        for r in rows:
            jobs.retry_chapter(conn, r["id"], owner, "collect")
    finally:
        conn.close()
    print(f"{len(rows)} chapter dari {host} diantrekan ulang.")
    wake()
    return 0


def cmd_compare(a) -> int:
    from .compare import compare

    rep = compare(a.chapter, a.variants, Path(a.out), sample_pages=a.pages)
    for v in rep["variants"]:
        u = v["total_usage"]
        print(f"{v['variant']:8s} {v['total_seconds']:7.1f} dtk (terjemah {v['translate_seconds']}, koreksi "
              f"{v['polish_seconds']}) | {u['requests']} permintaan | in {u['prompt_tokens']} out "
              f"{u['completion_tokens']} (berpikir {u['reasoning_tokens']}) | ${u.get('cost_usd', 0):.4f}")
    print("Laporan:", Path(a.out) / "report.json")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="pt", description="Engine personal-translator")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="cek .env, terapkan migrasi, buat pemilik").set_defaults(fn=cmd_init)

    d = sub.add_parser("db", help="migrasi database")
    d.add_argument("action", choices=["migrate", "status"])
    d.set_defaults(fn=cmd_db)

    i = sub.add_parser("import-library", help="impor library lama (folder Drive) ke DB + storage")
    i.add_argument("dir")
    i.add_argument("--only", nargs="*", help='mis. "the-secret-of-the-partner-next-to-you/ch-016"')
    i.set_defaults(fn=cmd_import_library)

    f = sub.add_parser("fetch", help="ambil satu chapter ke folder lokal (uji adapter/verifikasi)")
    f.add_argument("url")
    f.add_argument("--out", required=True)
    f.add_argument("--show", action="store_true", help="tampilkan browser (untuk verifikasi anti-bot)")
    f.add_argument("--compare", help="folder pembanding (sha256 per halaman)")
    f.set_defaults(fn=cmd_fetch)

    ad = sub.add_parser("add", help="tambah chapter: URL (diambil otomatis) atau --from folder/zip")
    ad.add_argument("urls", nargs="*")
    ad.add_argument("--from", dest="source", help="folder atau .zip berisi gambar halaman")
    ad.add_argument("--series", help="slug/judul seri (wajib untuk --from)")
    ad.add_argument("--chapter", help="nomor chapter (wajib untuk --from)")
    ad.add_argument("--title", help="judul seri (untuk --from)")
    ad.add_argument("--site", help="situs asal (untuk --from), mis. toonz.to")
    ad.add_argument("--force", action="store_true", help="ulangi chapter yang sudah terbit")
    ad.add_argument("--run", action="store_true", help="langsung jalankan worker sampai antrean kosong")
    ad.set_defaults(fn=cmd_add)

    w = sub.add_parser("worker", help="jalankan antrean")
    w.add_argument("--once", action="store_true", help="berhenti saat antrean kosong")
    w.add_argument("--idle-poll", type=int, default=600, help="detik antar-cek saat antrean kosong")
    w.set_defaults(fn=cmd_worker)

    s = sub.add_parser("status", help="ringkasan chapter, antrean, batch GPU, biaya")
    s.add_argument("--all", action="store_true", help="termasuk chapter yang sudah lama terbit")
    s.set_defaults(fn=cmd_status)

    r = sub.add_parser("retry", help="ulangi chapter dari tahap tertentu")
    r.add_argument("chapter", help='"<seri>/<nomor>"')
    r.add_argument("--from", dest="stage", default="collect", choices=["collect", "detect", "translate", "publish"])
    r.set_defaults(fn=cmd_retry)

    v = sub.add_parser("verify", help="buka browser untuk verifikasi anti-bot situs, lalu ulangi chapter-nya")
    v.add_argument("url")
    v.set_defaults(fn=cmd_verify)

    cp = sub.add_parser("compare", help="bandingkan varian terjemahan (waktu, token, biaya, render); tanpa ubah DB")
    cp.add_argument("chapter", help='"<seri>/<nomor>"')
    cp.add_argument("--variants", nargs="+", default=["default", "low"],
                    choices=["default", "low", "medium", "high"], help="mode berpikir (reasoning_effort)")
    cp.add_argument("--out", required=True)
    cp.add_argument("--pages", nargs="*", default=[], help='halaman untuk gambar berdampingan, mis. 003 011')
    cp.set_defaults(fn=cmd_compare)

    c = sub.add_parser("check", help="cek kelengkapan chapter di DB + storage")
    c.add_argument("chapter", nargs="?", help='"<series>/<nomor>", kosong = semua')
    c.add_argument("--against", help="folder library lama untuk dibandingkan sha256 per objek")
    c.set_defaults(fn=cmd_check)

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # noqa: BLE001
        print("GAGAL:", config.redact(f"{type(e).__name__}: {e}"), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
