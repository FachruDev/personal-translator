"""Perintah `pt` (fase 1: init, db, import-library, check). Lihat docs/worker-design.md §9."""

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
