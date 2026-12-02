"""`pt check`: pastikan setiap chapter di DB lengkap di Object Storage (dan opsional identik dengan sumber lokal)."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import db
from .storage import Storage, chapter_number_str, det_key

LEGACY_DIR = {"raw": "raw", "clean": "clean", "out": "id"}


def _chapters(conn, which: str | None):
    sql = ("SELECT c.id, c.number, c.status, c.page_count, c.meta, s.slug FROM chapters c "
           "JOIN series s ON s.id = c.series_id")
    rows = conn.execute(sql + " ORDER BY s.slug, c.number").fetchall()
    if which:
        slug, _, num = which.partition("/")
        rows = [r for r in rows if r["slug"] == slug and (not num or chapter_number_str(r["number"]) ==
                                                           chapter_number_str(num.removeprefix("ch-")))]
    return rows


def check(which: str | None = None, against: Path | None = None, log=print) -> list[dict]:
    """against: folder library lama; bila diisi, setiap objek diunduh dan dibandingkan sha256 dengan file lokal."""
    st = Storage.from_settings()
    out = []
    conn = db.connect()
    try:
        owner = db.owner_id(conn)
        for ch in _chapters(conn, which):
            pages = conn.execute("SELECT idx, raw_key, clean_key, out_key FROM pages WHERE chapter_id = %s "
                                 "ORDER BY idx", (ch["id"],)).fetchall()
            reg = conn.execute(
                """SELECT count(*) AS n,
                          count(*) FILTER (WHERE category IS NOT NULL) AS read,
                          count(*) FILTER (WHERE translate AND coalesce(translated_text, '') <> '') AS translated
                   FROM regions r JOIN pages p ON p.id = r.page_id WHERE p.chapter_id = %s""",
                (ch["id"],)).fetchone()
            keys = [(kind, p["idx"], p[f"{kind}_key"]) for p in pages for kind in ("raw", "clean", "out")
                    if p[f"{kind}_key"]]
            dk = det_key(owner, ch["slug"], ch["number"])
            legacy = None
            if against:
                legacy = Path(against) / ch["slug"] / (ch["meta"].get("legacy_folder") or "")

            def one(item):
                kind, idx, key = item
                if legacy is None:
                    return (key, "ok" if st.head(key) is not None else "missing")
                local = legacy / LEGACY_DIR[kind] / Path(key).name
                try:
                    data = st.get_bytes(key)
                except RuntimeError:
                    return (key, "missing")
                if not local.exists():
                    return (key, "no-local")
                same = hashlib.sha256(data).digest() == hashlib.sha256(local.read_bytes()).digest()
                return (key, "ok" if same else "differs")

            with ThreadPoolExecutor(8) as ex:
                res = list(ex.map(one, keys))
            bad = [(k, s) for k, s in res if s != "ok"]
            det_ok = st.head(dk) is not None
            r = {"chapter": f"{ch['slug']}/{chapter_number_str(ch['number'])}", "status": ch["status"],
                 "pages": len(pages), "page_count": ch["page_count"], "objects_checked": len(res),
                 "objects_bad": bad[:10], "objects_bad_count": len(bad), "det_json": det_ok,
                 "regions": reg["n"], "regions_read": reg["read"], "regions_translated": reg["translated"],
                 "mode": "sha256 vs lokal" if legacy is not None else "keberadaan"}
            r["ok"] = not bad and det_ok and len(pages) == (ch["page_count"] or 0)
            log(f"{r['chapter']}: {'OK' if r['ok'] else 'BERMASALAH'} | {len(pages)} halaman, "
                f"{len(res)} objek ({r['mode']}), {len(bad)} bermasalah, det.json {'ada' if det_ok else 'TIDAK ADA'}, "
                f"region {reg['n']} (terbaca {reg['read']}, terjemahan {reg['translated']}), status {ch['status']}")
            out.append(r)
    finally:
        conn.close()
    return out
