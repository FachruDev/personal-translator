import "server-only";

import { sql } from "drizzle-orm";

import { db } from "@/lib/db";
import type { RunningJob } from "@/lib/progress";
import { SQL_TIME_ZONE } from "@/lib/time";

/** Kueri area pengelola (dipanggil hanya setelah requireOwner). */

export type WorkerState = { alive: boolean; seenAt: Date | null; worker: string | null };

export async function workerState(): Promise<WorkerState> {
  const r = await db.execute(sql`select worker, seen_at from worker_heartbeat order by seen_at desc limit 1`);
  const row = r.rows[0];
  if (!row) return { alive: false, seenAt: null, worker: null };
  const seenAt = new Date(String(row.seen_at));
  // worker menganggur menyentuh DB tiap ±10 mnt -> dianggap hidup bila terlihat dalam 15 mnt
  return { alive: Date.now() - seenAt.getTime() < 15 * 60 * 1000, seenAt, worker: String(row.worker) };
}

export type AdminChapter = {
  id: string;
  slug: string;
  title: string;
  number: string;
  status: string;
  error: string | null;
  pageCount: number | null;
  updatedAt: Date;
  active: string | null;
  cost: number;
  /** Job yang sedang berjalan beserta progresnya (null bila tidak ada). */
  running: RunningJob | null;
};

/**
 * Chapter untuk halaman pengelola. onlyOpen: belum terbit atau berubah 2 hari terakhir. statuses: hanya status ini
 * (filter halaman Status; nilai dari lib/status-filter, bukan dari input bebas).
 */
export async function adminChapters(
  ownerId: string,
  onlyOpen: boolean,
  limit = 60,
  statuses?: readonly string[],
): Promise<AdminChapter[]> {
  const r = await db.execute(sql`
    select c.id, s.slug, s.title, c.number::text as number, c.status, c.error, c.page_count, c.updated_at,
      (select string_agg(j.kind || ':' || j.status, ', ' order by j.created_at) from jobs j
        where j.chapter_id = c.id and j.status in ('queued','running')) as active,
      (select coalesce(sum(u.cost_usd), 0) from usage u join jobs j on j.id = u.job_id where j.chapter_id = c.id) as cost,
      (select jsonb_build_object('kind', j.kind, 'attempts', j.attempts, 'max', j.max_attempts, 'started', j.started_at,
                                 'progress', j.payload->'progress', 'last_error', j.payload->>'last_error')
        from jobs j where j.chapter_id = c.id and j.status = 'running' order by j.started_at desc limit 1) as running
    from chapters c join series s on s.id = c.series_id
    where c.owner_id = ${ownerId} ${onlyOpen ? sql`and (c.status <> 'published' or c.updated_at > now() - interval '2 days')` : sql``}
      ${statuses?.length ? sql`and c.status in (${sql.join(statuses.map((s) => sql`${s}`), sql`, `)})` : sql``}
    order by c.updated_at desc limit ${limit}`);
  return r.rows.map((x) => ({
    id: String(x.id),
    slug: String(x.slug),
    title: String(x.title),
    number: String(x.number),
    status: String(x.status),
    error: (x.error as string | null) ?? null,
    pageCount: x.page_count == null ? null : Number(x.page_count),
    updatedAt: new Date(String(x.updated_at)),
    active: (x.active as string | null) ?? null,
    cost: Number(x.cost),
    running: (x.running as RunningJob | null) ?? null,
  }));
}

/** Jumlah chapter per status (untuk angka di chip filter halaman Status). */
export async function chapterStatusCounts(ownerId: string): Promise<Record<string, number>> {
  const r = await db.execute(sql`select status, count(*)::int as n from chapters where owner_id = ${ownerId} group by status`);
  return Object.fromEntries(r.rows.map((x) => [String(x.status), Number(x.n)]));
}

export type RequestRow ={ id: string; status: string; action: string; createdAt: Date; error: string | null; result: unknown };

export async function recentRequests(ownerId: string, limit = 10): Promise<RequestRow[]> {
  const r = await db.execute(sql`
    select id, status, payload, created_at, error from jobs
    where kind = 'request' and owner_id = ${ownerId} order by created_at desc limit ${limit}`);
  return r.rows.map((x) => {
    const p = (x.payload ?? {}) as Record<string, unknown>;
    return {
      id: String(x.id),
      status: String(x.status),
      action: String(p.action ?? "?"),
      createdAt: new Date(String(x.created_at)),
      error: (x.error as string | null) ?? null,
      result: p.result ?? null,
    };
  });
}

export async function recentEvents(limit = 12) {
  const r = await db.execute(sql`select created_at, level, message from job_events order by id desc limit ${limit}`);
  return r.rows.map((x) => ({ at: new Date(String(x.created_at)), level: String(x.level), message: String(x.message) }));
}

export async function lastBatch() {
  const r = await db.execute(sql`
    select id, backend, status, page_count, gpu_seconds, created_at from gpu_batches order by created_at desc limit 1`);
  const x = r.rows[0];
  return x
    ? { id: String(x.id), backend: String(x.backend), status: String(x.status), pages: Number(x.page_count ?? 0),
        gpuSeconds: x.gpu_seconds == null ? null : Number(x.gpu_seconds), createdAt: new Date(String(x.created_at)) }
    : null;
}

export async function costSummary(ownerId: string) {
  const months = await db.execute(sql`
    select to_char(date_trunc('month', u.created_at at time zone ${SQL_TIME_ZONE}), 'YYYY-MM') as month,
           coalesce(sum(u.cost_usd), 0) as cost, coalesce(sum(u.input_tokens), 0) as input_tokens,
           coalesce(sum(u.output_tokens), 0) as output_tokens, coalesce(sum(u.gpu_seconds), 0) as gpu_seconds,
           count(*) filter (where u.provider not in ('kaggle', 'colab', 'fake')) as requests
    from usage u where u.owner_id = ${ownerId}
    group by 1 order by 1 desc limit 12`);
  const week = await db.execute(sql`
    select coalesce(sum(gpu_seconds), 0) as gpu from usage
    where owner_id = ${ownerId} and created_at > now() - interval '7 days'`);
  return {
    months: months.rows.map((m) => ({
      month: String(m.month),
      cost: Number(m.cost),
      inputTokens: Number(m.input_tokens),
      outputTokens: Number(m.output_tokens),
      gpuSeconds: Number(m.gpu_seconds),
      requests: Number(m.requests),
    })),
    gpuSecondsLast7d: Number(week.rows[0]?.gpu ?? 0),
  };
}

export async function adminSeriesList(ownerId: string) {
  const r = await db.execute(sql`
    select s.id, s.slug, s.title, s.synopsis is not null as has_synopsis, s.cover_key is not null as has_cover, s.is_private,
           count(c.id)::int as chapters
    from series s left join chapters c on c.series_id = s.id
    where s.owner_id = ${ownerId} group by s.id order by s.title`);
  return r.rows.map((x) => ({
    id: String(x.id), slug: String(x.slug), title: String(x.title), chapters: Number(x.chapters),
    hasSynopsis: Boolean(x.has_synopsis), hasCover: Boolean(x.has_cover), isPrivate: Boolean(x.is_private),
  }));
}

export async function adminSeries(ownerId: string, slug: string) {
  const r = await db.execute(sql`
    select id, slug, title, synopsis, cover_key, glossary, is_private from series where owner_id = ${ownerId} and slug = ${slug}`);
  const x = r.rows[0];
  return x
    ? { id: String(x.id), slug: String(x.slug), title: String(x.title), synopsis: (x.synopsis as string | null) ?? "",
        coverKey: (x.cover_key as string | null) ?? null, glossary: (x.glossary ?? {}) as Record<string, unknown>,
        isPrivate: Boolean(x.is_private) }
    : null;
}

/** Akun login: pemilik dulu, lalu pembaca yang paling baru aktif. `q` = cari username/nama. */
export async function accounts(q = "", limit = 200) {
  const term = q.trim() ? `%${q.trim().replace(/[%_\\]/g, (m) => `\\${m}`)}%` : null;
  const r = await db.execute(sql`
    select id, name, username, role, banned, must_change_password, created_at, last_active_at,
           count(*) over () as total
    from auth."user" u
    ${term ? sql`where u.username ilike ${term} or u.name ilike ${term}` : sql``}
    order by (role = 'owner') desc, last_active_at desc limit ${limit}`);
  const stats = await db.execute(sql`
    select count(*) filter (where role = 'reader')::int as readers,
           count(*) filter (where role = 'reader' and last_active_at > now() - interval '7 days')::int as active7,
           count(*) filter (where role = 'reader' and created_at > now() - interval '7 days')::int as new7
    from auth."user"`);
  const s = stats.rows[0] ?? {};
  return {
    total: Number(r.rows[0]?.total ?? 0),
    readers: Number(s.readers ?? 0),
    active7: Number(s.active7 ?? 0),
    new7: Number(s.new7 ?? 0),
    list: r.rows.map((x) => ({
      id: String(x.id), name: String(x.name), username: String(x.username ?? ""), role: String(x.role ?? "reader"),
      banned: Boolean(x.banned), mustChangePassword: Boolean(x.must_change_password),
      createdAt: new Date(String(x.created_at)), lastActive: new Date(String(x.last_active_at)),
    })),
  };
}
