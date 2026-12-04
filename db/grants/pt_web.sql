-- Hak akses role `pt_web` (dipakai web app, bukan engine). Idempoten; diterapkan oleh pemilik DB lewat
-- `pt db grants` SETELAH role dibuat (Neon: create role pt_web, akses read_only, skema public + auth).
-- Prinsip: web membaca konten; menulis hanya data pembaca (favorit, progres), akun (skema auth), permintaan kerja
-- (job 'request' saja, dijaga RLS), dan kolom seri yang boleh diubah pengelola. Tanpa DDL, tanpa hapus konten.

GRANT USAGE ON SCHEMA public, auth TO pt_web;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO pt_web;
-- tabel yang tidak dibutuhkan web (audit L3); preset Neon read_only juga memberi SELECT tabel baru -> cabut eksplisit
REVOKE SELECT ON regions, series_sources, schema_migrations FROM pt_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA auth TO pt_web;

GRANT INSERT, DELETE ON favorites TO pt_web;
GRANT INSERT, UPDATE ON reading_progress TO pt_web;
GRANT INSERT (owner_id, kind, payload) ON jobs TO pt_web;
GRANT UPDATE (title, synopsis, cover_key, glossary, is_private, updated_at) ON series TO pt_web;  -- is_private: 0006
REVOKE INSERT ON users FROM pt_web;
GRANT INSERT (name, auth_user_id), UPDATE (name, auth_user_id) ON users TO pt_web;  -- tanpa email: email = penanda pemilik konten

-- 0005: hapus otomatis pembaca tidak aktif (Vercel Cron). Hanya lewat fungsi SECURITY DEFINER yang menjaga pemilik.
GRANT EXECUTE ON FUNCTION public.purge_inactive_readers(interval) TO pt_web;

-- pt_web hanya boleh membuat job 'request' berstatus queued (engine = pemilik tabel, tidak terkena RLS)
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS jobs_web_select ON jobs;
DROP POLICY IF EXISTS jobs_web_insert ON jobs;
CREATE POLICY jobs_web_select ON jobs FOR SELECT TO pt_web USING (true);
CREATE POLICY jobs_web_insert ON jobs FOR INSERT TO pt_web WITH CHECK (
  kind = 'request' AND status = 'queued' AND chapter_id IS NULL AND batch_id IS NULL
  AND payload->>'action' IN ('add_urls', 'import_zip', 'retry', 'review')
  AND owner_id IN (SELECT id FROM users WHERE email IS NOT NULL)  -- hanya atas nama pemilik konten
);
