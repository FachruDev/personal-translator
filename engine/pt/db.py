"""Koneksi Neon Postgres (psycopg 3) dan penerap migrasi SQL bernomor.

DATABASE_URL memakai pooler Neon (PgBouncer mode transaksi), jadi prepared statement otomatis dimatikan
(`prepare_threshold=None`) dan kunci yang dipakai hanya kunci level transaksi.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from . import config

MIGRATIONS_DIR = config.ROOT / "db" / "migrations"
_MIGRATION_LOCK = 7_340_001  # angka bebas untuk pg_advisory_xact_lock


def connect(autocommit: bool = True) -> psycopg.Connection:
    """Default autocommit: setiap perubahan yang harus atomik WAJIB dibungkus `with conn.transaction():`.
    (Tanpa autocommit, query pertama membuka transaksi implisit dan `conn.transaction()` hanya jadi savepoint
    yang ikut dibatalkan saat koneksi ditutup.)"""
    s = config.settings()
    try:
        return psycopg.connect(s.database_url, autocommit=autocommit, row_factory=dict_row,
                               prepare_threshold=None, connect_timeout=20,
                               application_name="pt-engine")
    except psycopg.Error as e:
        raise RuntimeError(config.redact(f"Gagal terhubung ke database: {e}")) from None


@contextlib.contextmanager
def transaction() -> Iterator[psycopg.Connection]:
    """`with db.transaction() as conn:` -> commit bila sukses, rollback bila error."""
    conn = connect()
    try:
        with conn.transaction():
            yield conn
    finally:
        conn.close()


def migration_files(directory: Path = MIGRATIONS_DIR) -> list[Path]:
    return sorted(p for p in directory.glob("*.sql") if p.stem[:4].isdigit())


def applied_migrations(conn: psycopg.Connection) -> set[str]:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations "
                 "(version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
    return {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}


def migrate(directory: Path = MIGRATIONS_DIR, log=print) -> list[str]:
    """Terapkan file `NNNN_nama.sql` yang belum tercatat, masing-masing dalam satu transaksi."""
    done: list[str] = []
    conn = connect()
    try:
        with conn.transaction():
            applied = applied_migrations(conn)
        for f in migration_files(directory):
            version = f.stem
            if version in applied:
                continue
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK,))
                if conn.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (version,)).fetchone():
                    continue  # diterapkan proses lain sementara kita menunggu kunci
                conn.execute(f.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
            log(f"migrasi diterapkan: {version}")
            done.append(version)
    finally:
        conn.close()
    return done


def ensure_owner(conn: psycopg.Connection, email: str) -> str:
    row = conn.execute(
        "INSERT INTO users (email) VALUES (%s) ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email "
        "RETURNING id", (email,)).fetchone()
    return str(row["id"])


def owner_id(conn: psycopg.Connection) -> str:
    email = config.settings().owner_email
    row = conn.execute("SELECT id FROM users WHERE email = %s", (email,)).fetchone()
    if not row:
        raise RuntimeError("Pemilik belum dibuat. Jalankan: pt init")
    return str(row["id"])
