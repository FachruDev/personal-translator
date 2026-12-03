"""`pt status`: ringkasan chapter, antrean, batch GPU, kejadian terbaru, dan biaya."""

from __future__ import annotations

from . import config, db, jobs
from .progress import describe
from .storage import chapter_number_str


def chapter_rows(conn, include_published: bool, limit: int = 30) -> list[dict]:
    where = "" if include_published else "WHERE c.status <> 'published' OR c.updated_at > now() - interval '1 day'"
    return conn.execute(
        f"""SELECT c.id, s.slug, c.number, c.status, c.page_count, c.error, c.updated_at,
                   (SELECT coalesce(sum(u.cost_usd), 0) FROM usage u JOIN jobs j ON j.id = u.job_id
                     WHERE j.chapter_id = c.id) AS cost,
                   (SELECT string_agg(j.kind || ':' || j.status || CASE WHEN j.run_after > now()
                        THEN ' (lagi ' || ceil(extract(epoch FROM j.run_after - now()) / 60) || ' mnt)' ELSE '' END,
                        ', ' ORDER BY j.created_at)
                      FROM jobs j WHERE j.chapter_id = c.id AND j.status IN ('queued', 'running')) AS active,
                   (SELECT jsonb_build_object('kind', j.kind, 'attempts', j.attempts, 'max', j.max_attempts,
                                              'started', j.started_at, 'progress', j.payload->'progress',
                                              'last_error', j.payload->>'last_error')
                      FROM jobs j WHERE j.chapter_id = c.id AND j.status = 'running'
                      ORDER BY j.started_at DESC LIMIT 1) AS running
            FROM chapters c JOIN series s ON s.id = c.series_id {where}
            ORDER BY c.updated_at DESC LIMIT %s""", (limit,)).fetchall()


def summary(include_published: bool = False) -> dict:
    conn = db.connect()
    try:
        chapters = chapter_rows(conn, include_published)
        batch = conn.execute("SELECT id, owner_id, backend, status, page_count, kernel_version, created_at, "
                             "started_at FROM gpu_batches ORDER BY created_at DESC LIMIT 1").fetchone()
        events = conn.execute("SELECT created_at, level, message FROM job_events ORDER BY id DESC LIMIT 8").fetchall()
        return {"chapters": chapters, "queue": jobs.queue_summary(conn), "last_batch": batch,
                "events": list(reversed(events)), "gpu_code": _gpu_code(batch)}
    finally:
        conn.close()


def _gpu_code(batch: dict | None) -> str | None:
    """Kode sementara batch mode semi yang masih menunggu (dibuat saat diminta, tidak disimpan)."""
    if not batch:
        return None
    from .detect.batch import manual_code
    from .storage import Storage

    try:
        return manual_code(Storage.from_settings(), batch)
    except Exception:  # noqa: BLE001  (storage sementara tidak bisa dihubungi: status tetap tampil)
        return None


def render(s: dict) -> str:
    lines = []
    lines.append("Antrean: " + (", ".join(f"{k}={v}" for k, v in s["queue"].items()) or "kosong"))
    b = s["last_batch"]
    if b:
        mode = "semi" if b.get("backend") == "colab" else "auto"
        lines.append(f"Batch GPU terakhir: {str(b['id'])[:8]} {b['status']} ({b['page_count']} hal., mode {mode}, "
                     f"kernel v{b['kernel_version']}, {config.wib(b['created_at']):%d/%m %H:%M} WIB)")
    if s.get("gpu_code"):
        lines.append("Batch semi menunggu. Notebook penjaga yang sedang jalan akan mengambilnya otomatis; tanpa "
                     "penjaga, tempel kode ini ke satu sel notebook Kaggle/Colab (GPU, Internet ON) lalu Run "
                     "(kode penjaga: tool gpu_guard):")
        lines.append(s["gpu_code"])
    lines.append("")
    for c in s["chapters"]:
        num = chapter_number_str(c["number"])
        line = f"{c['slug']}/{num}: {c['status']}"
        if c["page_count"]:
            line += f", {c['page_count']} hal."
        if c["cost"]:
            line += f", ${float(c['cost']):.4f}"
        if c["active"]:
            line += f" | job: {c['active']}"
        lines.append(line)
        prog = describe(c.get("running"))
        if prog:
            lines.append(f"    > {prog}")  # ASCII: konsol Windows (cp1252) tidak bisa mencetak simbol panah
        if c["error"] and c["status"] != "published":
            lines.append(f"    ! {c['error'][:200]}")
    if s["events"]:
        lines.append("")
        lines.append("Kejadian terbaru (WIB):")
        for e in s["events"]:
            lines.append(f"  {config.wib(e['created_at']):%H:%M} {e['level']}: {e['message'][:160]}")
    return "\n".join(lines)
