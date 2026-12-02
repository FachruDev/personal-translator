-- 0002: kebutuhan web app di sisi engine (docs/superpowers/specs/2026-12-02-web-app-design.md §6.2).
-- Aditif saja (kolom boleh kosong, tabel baru), aman diterapkan saat worker lama masih berjalan.
-- Tabel akun Better Auth menyusul di 0003 (skema `auth`).

-- pembaca memakai username, jadi email engine tidak wajib; baris users dihubungkan ke akun login
ALTER TABLE users ALTER COLUMN email DROP NOT NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS auth_user_id text UNIQUE;

ALTER TABLE series ADD COLUMN IF NOT EXISTS synopsis text;

CREATE TABLE IF NOT EXISTS favorites (
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  series_id uuid NOT NULL REFERENCES series(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, series_id)
);

-- "lanjutkan membaca" & riwayat: progres terbaru per akun
CREATE INDEX IF NOT EXISTS reading_progress_recent ON reading_progress (owner_id, updated_at DESC);

-- web menampilkan "worker hidup / terakhir terlihat"
CREATE TABLE IF NOT EXISTS worker_heartbeat (
  worker text PRIMARY KEY,
  started_at timestamptz NOT NULL DEFAULT now(),
  seen_at timestamptz NOT NULL DEFAULT now(),
  info jsonb NOT NULL DEFAULT '{}'
);

-- job dari web (chapter_id kosong): kind = 'request', payload.action = add_urls | import_zip | retry
CREATE INDEX IF NOT EXISTS jobs_requests ON jobs (created_at DESC) WHERE kind = 'request';
