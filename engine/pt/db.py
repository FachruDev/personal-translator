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
    url, extra = s.database_url, {}
    schema = config.env("PT_DB_SCHEMA")
    if schema:
        # Skema terpisah (tes integrasi): search_path level sesi tidak bertahan di pooler mode transaksi,
        # jadi pakai endpoint langsung (host tanpa "-pooler") + opsi startup.
        if not schema.replace("_", "").isalnum():
            raise ValueError("PT_DB_SCHEMA hanya boleh huruf, angka, dan _")
        url = url.replace("-pooler.", ".", 1)
        extra["options"] = f"-c search_path={schema},public"
    # TCP keepalive: Neon kadang memutus koneksi tanpa memberi tahu klien. Tanpa keepalive, query berikutnya
    # menunggu jawaban SELAMANYA (terjadi di ch-18: translate macet 3,5 jam). Dengan ini koneksi mati
    # terdeteksi dalam ±1 menit lalu menjadi OperationalError yang bisa ditangani (sambung ulang / retry job).
    keepalive = {"keepalives": 1, "keepalives_idle": 30, "keepalives_interval": 10, "keepalives_count": 3}
    try:
        return psycopg.connect(url, autocommit=autocommit, row_factory=dict_row,
                               prepare_threshold=None, connect_timeout=20,
                               application_name="pt-engine", **keepalive, **extra)
    except psycopg.Error as e:
        raise RuntimeError(config.redact(f"Gagal terhubung ke database: {e}")) from None


class LiveConn:
    """Koneksi yang menyambung ulang sendiri. Neon menutup koneksi yang menganggur beberapa menit (terlihat
    saat e2e: "SSL error: unexpected eof" setelah ±4 mnt menunggu GLM), jadi sebelum dipakai lagi setelah lama
    diam, koneksi diuji dengan SELECT 1 dan diganti bila putus. API-nya sama dengan psycopg.Connection untuk
    `execute`, `cursor`, dan `transaction` (yang dipakai engine)."""

    # 4 Des 2026: Neon juga menutup koneksi yang baru diam 15-45 dtk (selama satu permintaan GLM), lalu simpan
    # hasil di dalam transaksi gagal "server closed the connection unexpectedly" (ch 1 & 3 gagal 2x). Uji koneksi
    # sebelum dipakai bila diam > 8 dtk: SELECT 1 hanya puluhan milidetik, jauh lebih murah dari job yang diulang.
    def __init__(self, max_idle_s: float = 8.0):
        self.max_idle_s = max_idle_s
        self._c: psycopg.Connection | None = None
        self._last = 0.0

    def _get(self) -> psycopg.Connection:
        import time

        c = self._c
        if c is None or c.closed or c.broken:
            self._replace()
        elif time.monotonic() - self._last > self.max_idle_s and c.info.transaction_status == 0:  # IDLE
            try:
                c.execute("SELECT 1")
            except psycopg.Error:
                self._replace()
        self._last = time.monotonic()
        return self._c

    def _replace(self) -> None:
        if self._c is not None:
            with contextlib.suppress(Exception):
                self._c.close()
        self._c = connect()

    def execute(self, *a, **kw):
        """Di luar transaksi: bila koneksi ternyata putus (Neon kadang menutupnya < max_idle_s), sambung ulang
        lalu coba SEKALI lagi. Perintah engine idempoten (upsert/update per kunci), jadi aman diulang."""
        c = self._get()
        if c.info.transaction_status != 0:  # di dalam transaksi: jangan diulang diam-diam
            return c.execute(*a, **kw)
        try:
            return c.execute(*a, **kw)
        except psycopg.OperationalError:
            if not (c.closed or c.broken):
                raise
            self._replace()
            return self._c.execute(*a, **kw)

    def cursor(self, *a, **kw):
        return self._get().cursor(*a, **kw)

    def transaction(self, *a, **kw):
        return self._get().transaction(*a, **kw)

    def close(self) -> None:
        if self._c is not None:
            with contextlib.suppress(Exception):
                self._c.close()
            self._c = None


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


def migrate(directory: Path = MIGRATIONS_DIR, log=print, substitute: dict[str, str] | None = None) -> list[str]:
    """Terapkan file `NNNN_nama.sql` yang belum tercatat, masing-masing dalam satu transaksi.

    `substitute` (khusus tes): ganti teks di SQL, mis. skema tetap `auth` -> skema sementara, agar tes di skema
    sementara tidak pernah membuat objek di skema sungguhan."""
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
                sql_text = f.read_text(encoding="utf-8")
                for a, b in (substitute or {}).items():
                    sql_text = sql_text.replace(a, b)
                conn.execute(sql_text)
                conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
            log(f"migrasi diterapkan: {version}")
            done.append(version)
    finally:
        conn.close()
    return done


GRANTS_DIR = config.ROOT / "db" / "grants"


def apply_grants(directory: Path = GRANTS_DIR) -> list[str]:
    """Terapkan db/grants/<role>.sql untuk setiap role yang ADA di database ini (idempoten)."""
    done = []
    conn = connect()
    try:
        for f in sorted(directory.glob("*.sql")):
            role = f.stem
            if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
                continue
            with conn.transaction():
                conn.execute(f.read_text(encoding="utf-8"))
            done.append(role)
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
