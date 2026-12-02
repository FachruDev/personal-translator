"""`pt status`: ringkasan chapter, antrean, batch GPU, kejadian terbaru, dan biaya."""

from __future__ import annotations

from . import db, jobs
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
                      FROM jobs j WHERE j.chapter_id = c.id AND j.status IN ('queued', 'running')) AS active
            FROM chapters c JOIN series s ON s.id = c.series_id {where}
            ORDER BY c.updated_at DESC LIMIT %s""", (limit,)).fetchall()


def summary(include_published: bool = False) -> dict:
    conn = db.connect()
    try:
        chapters = chapter_rows(conn, include_published)
        batch = conn.execute("SELECT id, status, page_count, kernel_version, created_at, started_at "
                             "FROM gpu_batches ORDER BY created_at DESC LIMIT 1").fetchone()
        events = conn.execute("SELECT created_at, level, message FROM job_events ORDER BY id DESC LIMIT 8").fetchall()
        return {"chapters": chapters, "queue": jobs.queue_summary(conn), "last_batch": batch,
                "events": list(reversed(events))}
    finally:
        conn.close()


def render(s: dict) -> str:
    lines = []
    lines.append("Antrean: " + (", ".join(f"{k}={v}" for k, v in s["queue"].items()) or "kosong"))
    b = s["last_batch"]
    if b:
        lines.append(f"Batch GPU terakhir: {str(b['id'])[:8]} {b['status']} ({b['page_count']} hal., "
                     f"kernel v{b['kernel_version']}, {b['created_at']:%d/%m %H:%M} UTC)")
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
        if c["error"] and c["status"] != "published":
            lines.append(f"    ! {c['error'][:200]}")
    if s["events"]:
        lines.append("")
        lines.append("Kejadian terbaru:")
        for e in s["events"]:
            lines.append(f"  {e['created_at']:%H:%M} {e['level']}: {e['message'][:160]}")
    return "\n".join(lines)
