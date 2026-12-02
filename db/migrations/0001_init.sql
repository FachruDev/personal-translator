-- 0001: skema awal engine (docs/worker-design.md §6).
-- Status disimpan sebagai text (bukan enum) agar status baru tidak butuh migrasi.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email text UNIQUE NOT NULL,
  name text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE series (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id),
  slug text NOT NULL,
  title text NOT NULL,
  source_lang text NOT NULL DEFAULT 'en',
  target_lang text NOT NULL DEFAULT 'id',
  cover_key text,
  glossary jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_id, slug)
);

-- satu seri bisa punya slug berbeda di tiap situs (comix: "5zy1m-...", toonz: "the-secret-...")
CREATE TABLE series_sources (
  series_id uuid NOT NULL REFERENCES series(id) ON DELETE CASCADE,
  site text NOT NULL,
  source_slug text NOT NULL,
  PRIMARY KEY (site, source_slug, series_id)
);

CREATE TABLE chapters (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  series_id uuid NOT NULL REFERENCES series(id) ON DELETE CASCADE,
  owner_id uuid NOT NULL REFERENCES users(id),
  number numeric NOT NULL,
  title text,
  source_url text,
  source_site text,
  status text NOT NULL DEFAULT 'queued',
  error text,
  page_count int,
  meta jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz,
  UNIQUE (series_id, number)
);
CREATE INDEX chapters_owner_status ON chapters (owner_id, status);

CREATE TABLE pages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  chapter_id uuid NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  idx int NOT NULL,
  width int,
  height int,
  bytes int,
  raw_key text NOT NULL,
  clean_key text,
  out_key text,
  UNIQUE (chapter_id, idx)
);

CREATE TABLE regions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  page_id uuid NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
  region_key text NOT NULL,              -- "<idx>:<x0>,<y0>,<x1>,<y1>"
  ord int NOT NULL,                      -- urutan baca di halaman (n pada ID prompt "<hal>-<n>")
  bbox int[] NOT NULL,
  bubble_bbox int[],
  label text NOT NULL,
  score real,
  category text,
  source_text text,
  translated_text text,
  translated_before_polish text,
  polished boolean NOT NULL DEFAULT false,
  translate boolean,
  model text,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (page_id, region_key)
);

CREATE TABLE gpu_batches (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id),
  backend text NOT NULL,                 -- kaggle | kaggle_dataset | colab
  status text NOT NULL DEFAULT 'preparing',
  kernel_version int,
  page_count int,
  gpu_seconds real,
  error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz,
  finished_at timestamptz
);

CREATE TABLE jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id),
  chapter_id uuid REFERENCES chapters(id) ON DELETE CASCADE,
  batch_id uuid REFERENCES gpu_batches(id),
  kind text NOT NULL,                    -- collect | detect | translate | publish
  status text NOT NULL DEFAULT 'queued', -- queued|running|done|failed|paused|blocked|needs_verification
  priority int NOT NULL DEFAULT 0,
  attempts int NOT NULL DEFAULT 0,
  max_attempts int NOT NULL DEFAULT 5,
  payload jsonb NOT NULL DEFAULT '{}',
  error text,
  run_after timestamptz NOT NULL DEFAULT now(),
  locked_by text,
  locked_until timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz,
  finished_at timestamptz
);
CREATE INDEX jobs_ready ON jobs (kind, run_after) WHERE status = 'queued';
CREATE UNIQUE INDEX jobs_one_active ON jobs (chapter_id, kind) WHERE status IN ('queued', 'running');

CREATE TABLE job_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_id uuid REFERENCES jobs(id) ON DELETE CASCADE,
  batch_id uuid REFERENCES gpu_batches(id),
  level text NOT NULL DEFAULT 'info',
  message text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE usage (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner_id uuid NOT NULL REFERENCES users(id),
  job_id uuid REFERENCES jobs(id) ON DELETE SET NULL,
  batch_id uuid REFERENCES gpu_batches(id),
  provider text NOT NULL,
  model text,
  input_tokens int,
  output_tokens int,
  gpu_seconds real,
  cost_usd numeric(10, 5),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE reading_progress (
  owner_id uuid NOT NULL REFERENCES users(id),
  chapter_id uuid NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  page_idx int NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, chapter_id)
);
