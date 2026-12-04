-- 0005: akun pembaca yang tidak aktif 60 hari dihapus otomatis (keputusan pemilik, 4 Des 2026).
-- "Aktif" = login, daftar, atau sesi diperpanjang (web mencatatnya di auth."user".last_active_at).
-- Akun pemilik (role owner / terhubung ke baris users pemilik konten) TIDAK PERNAH dihapus.

ALTER TABLE auth."user" ADD COLUMN IF NOT EXISTS last_active_at timestamptz NOT NULL DEFAULT now();

-- isi awal dari aktivitas sesi yang sudah ada
UPDATE auth."user" u SET last_active_at = greatest(
  u.created_at,
  coalesce((SELECT max(greatest(s.created_at, s.updated_at)) FROM auth.session s WHERE s.user_id = u.id), u.created_at)
);

CREATE INDEX IF NOT EXISTS auth_user_role_active_idx ON auth."user" (role, last_active_at);

-- Dijalankan web (role pt_web, lewat Vercel Cron) tanpa memberi pt_web hak DELETE luas: fungsi ini berjalan sebagai
-- pemilik skema dan hanya bisa menghapus pembaca yang memang tidak aktif. Minimal 30 hari agar tidak bisa disalahgunakan.
-- Nama tabel engine sengaja tidak diberi awalan skema: fungsi dibuat di skema migrasi (public di produksi, skema
-- sementara di tes engine) dan search_path-nya dikunci ke skema itu di bawah (wajib untuk SECURITY DEFINER).
CREATE OR REPLACE FUNCTION purge_inactive_readers(max_idle interval DEFAULT interval '60 days')
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
  victims text[];
  n integer;
BEGIN
  IF max_idle < interval '30 days' THEN
    RAISE EXCEPTION 'max_idle minimal 30 hari';
  END IF;

  SELECT coalesce(array_agg(u.id), '{}') INTO victims
  FROM auth."user" u
  WHERE u.role = 'reader'
    AND u.last_active_at < now() - max_idle
    AND NOT EXISTS (SELECT 1 FROM users p WHERE p.auth_user_id = u.id AND p.email IS NOT NULL);

  IF cardinality(victims) = 0 THEN
    RETURN 0;
  END IF;

  -- data baca milik pembaca (favorites ikut terhapus lewat ON DELETE CASCADE dari users)
  DELETE FROM reading_progress rp
  USING users p
  WHERE rp.owner_id = p.id AND p.auth_user_id = ANY (victims) AND p.email IS NULL;

  DELETE FROM users p WHERE p.auth_user_id = ANY (victims) AND p.email IS NULL;

  -- akun login (sesi & kata sandi ikut terhapus lewat ON DELETE CASCADE)
  DELETE FROM auth."user" u WHERE u.id = ANY (victims) AND u.role = 'reader';
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END;
$$;

DO $$
BEGIN
  EXECUTE format('ALTER FUNCTION purge_inactive_readers(interval) SET search_path = pg_catalog, %I, pg_temp', current_schema());
END
$$;

REVOKE ALL ON FUNCTION purge_inactive_readers(interval) FROM PUBLIC;
