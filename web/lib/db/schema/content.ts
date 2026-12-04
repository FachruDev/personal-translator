import { sql } from "drizzle-orm";
import {
  boolean,
  integer,
  jsonb,
  numeric,
  pgTable,
  primaryKey,
  real,
  text,
  timestamp,
  uuid,
} from "drizzle-orm/pg-core";

/**
 * Cermin tabel engine (db/migrations/0001–0002, skema `public`). Hanya kolom yang dipakai web.
 * Sumber kebenaran skema = file SQL; jangan menjalankan migrasi Drizzle.
 */
const ts = (name: string) => timestamp(name, { withTimezone: true });

export const users = pgTable("users", {
  id: uuid("id").primaryKey().default(sql`gen_random_uuid()`),
  email: text("email"),
  name: text("name"),
  authUserId: text("auth_user_id").unique(),
  createdAt: ts("created_at").notNull().defaultNow(),
});

export const series = pgTable("series", {
  id: uuid("id").primaryKey(),
  ownerId: uuid("owner_id").notNull(),
  slug: text("slug").notNull(),
  title: text("title").notNull(),
  coverKey: text("cover_key"),
  synopsis: text("synopsis"),
  glossary: jsonb("glossary").$type<Glossary>().notNull(),
  /** Seri privat: hanya pemilik yang bisa melihat di web (migrasi 0006). */
  isPrivate: boolean("is_private").notNull().default(false),
  createdAt: ts("created_at").notNull(),
  updatedAt: ts("updated_at").notNull(),
});

export const chapters = pgTable("chapters", {
  id: uuid("id").primaryKey(),
  seriesId: uuid("series_id").notNull(),
  ownerId: uuid("owner_id").notNull(),
  number: numeric("number").notNull(),
  title: text("title"),
  sourceUrl: text("source_url"),
  sourceSite: text("source_site"),
  status: text("status").notNull(),
  error: text("error"),
  pageCount: integer("page_count"),
  meta: jsonb("meta").$type<Record<string, unknown>>().notNull(),
  createdAt: ts("created_at").notNull(),
  updatedAt: ts("updated_at").notNull(),
  publishedAt: ts("published_at"),
});

export const pages = pgTable("pages", {
  id: uuid("id").primaryKey(),
  chapterId: uuid("chapter_id").notNull(),
  idx: integer("idx").notNull(),
  width: integer("width"),
  height: integer("height"),
  rawKey: text("raw_key").notNull(),
  cleanKey: text("clean_key"),
  outKey: text("out_key"),
});

export const favorites = pgTable(
  "favorites",
  {
    userId: uuid("user_id").notNull(),
    seriesId: uuid("series_id").notNull(),
    createdAt: ts("created_at").notNull().defaultNow(),
  },
  (t) => [primaryKey({ columns: [t.userId, t.seriesId] })],
);

export const readingProgress = pgTable(
  "reading_progress",
  {
    ownerId: uuid("owner_id").notNull(), // = pembaca (users.id)
    chapterId: uuid("chapter_id").notNull(),
    pageIdx: integer("page_idx").notNull(),
    updatedAt: ts("updated_at").notNull().defaultNow(),
  },
  (t) => [primaryKey({ columns: [t.ownerId, t.chapterId] })],
);

export const jobs = pgTable("jobs", {
  id: uuid("id").primaryKey().default(sql`gen_random_uuid()`),
  ownerId: uuid("owner_id").notNull(),
  chapterId: uuid("chapter_id"),
  batchId: uuid("batch_id"),
  kind: text("kind").notNull(),
  status: text("status").notNull().default("queued"),
  attempts: integer("attempts").notNull().default(0),
  payload: jsonb("payload").$type<Record<string, unknown>>().notNull().default({}),
  error: text("error"),
  runAfter: ts("run_after").notNull().defaultNow(),
  createdAt: ts("created_at").notNull().defaultNow(),
  startedAt: ts("started_at"),
  finishedAt: ts("finished_at"),
});

export const jobEvents = pgTable("job_events", {
  id: integer("id").primaryKey(),
  jobId: uuid("job_id"),
  batchId: uuid("batch_id"),
  level: text("level").notNull(),
  message: text("message").notNull(),
  createdAt: ts("created_at").notNull(),
});

export const gpuBatches = pgTable("gpu_batches", {
  id: uuid("id").primaryKey(),
  backend: text("backend").notNull(),
  status: text("status").notNull(),
  pageCount: integer("page_count"),
  gpuSeconds: real("gpu_seconds"),
  error: text("error"),
  createdAt: ts("created_at").notNull(),
  startedAt: ts("started_at"),
  finishedAt: ts("finished_at"),
});

export const usage = pgTable("usage", {
  id: integer("id").primaryKey(),
  jobId: uuid("job_id"),
  batchId: uuid("batch_id"),
  provider: text("provider").notNull(),
  model: text("model"),
  inputTokens: integer("input_tokens"),
  outputTokens: integer("output_tokens"),
  gpuSeconds: real("gpu_seconds"),
  costUsd: numeric("cost_usd"),
  createdAt: ts("created_at").notNull(),
});

export const workerHeartbeat = pgTable("worker_heartbeat", {
  worker: text("worker").primaryKey(),
  startedAt: ts("started_at").notNull(),
  seenAt: ts("seen_at").notNull(),
  info: jsonb("info").$type<Record<string, unknown>>().notNull(),
});

export type Glossary = {
  names?: string[];
  style?: string;
  terms?: Record<string, string>;
  notes?: string;
  translate?: string[];
};

