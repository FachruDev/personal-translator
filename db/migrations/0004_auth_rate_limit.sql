-- 0004: batas percobaan login Better Auth disimpan di database (bukan memori), supaya tetap berlaku di
-- hosting serverless (Vercel) yang menjalankan banyak instance.
CREATE TABLE IF NOT EXISTS auth.rate_limit (
  id text PRIMARY KEY,
  key text NOT NULL UNIQUE,
  count integer NOT NULL,
  last_request bigint NOT NULL
);
