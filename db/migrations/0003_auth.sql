-- 0003: tabel akun Better Auth 1.7 (plugin username + admin) di skema terpisah `auth`.
-- Kolom snake_case; web memetakan nama field Better Auth (camelCase) lewat skema Drizzle (web/lib/db/schema).
-- Better Auth adalah satu-satunya sumber kebenaran untuk login, peran (role), dan nonaktif (banned).

CREATE SCHEMA IF NOT EXISTS auth;

CREATE TABLE auth."user" (
  id text PRIMARY KEY,
  name text NOT NULL,
  email text NOT NULL UNIQUE,                 -- pembaca tanpa email memakai placeholder <username>@users.local
  email_verified boolean NOT NULL DEFAULT false,
  image text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  username text UNIQUE,
  display_username text,
  role text NOT NULL DEFAULT 'reader',        -- owner | reader
  banned boolean NOT NULL DEFAULT false,
  ban_reason text,
  ban_expires timestamptz,
  must_change_password boolean NOT NULL DEFAULT false
);

CREATE TABLE auth.session (
  id text PRIMARY KEY,
  expires_at timestamptz NOT NULL,
  token text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  ip_address text,
  user_agent text,
  user_id text NOT NULL REFERENCES auth."user"(id) ON DELETE CASCADE,
  impersonated_by text
);
CREATE INDEX auth_session_user_idx ON auth.session (user_id);

CREATE TABLE auth.account (
  id text PRIMARY KEY,
  account_id text NOT NULL,
  provider_id text NOT NULL,
  user_id text NOT NULL REFERENCES auth."user"(id) ON DELETE CASCADE,
  access_token text,
  refresh_token text,
  id_token text,
  access_token_expires_at timestamptz,
  refresh_token_expires_at timestamptz,
  scope text,
  password text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX auth_account_user_idx ON auth.account (user_id);

CREATE TABLE auth.verification (
  id text PRIMARY KEY,
  identifier text NOT NULL,
  value text NOT NULL,
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX auth_verification_identifier_idx ON auth.verification (identifier);

-- baris users engine (pemilik konten, progres, favorit) dihubungkan ke akun login
ALTER TABLE users ADD CONSTRAINT users_auth_user_fk
  FOREIGN KEY (auth_user_id) REFERENCES auth."user"(id) ON DELETE SET NULL;
