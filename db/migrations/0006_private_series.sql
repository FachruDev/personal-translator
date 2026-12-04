-- 0006: seri privat (keputusan pemilik, 4 Des 2026). Seri dengan is_private = true hanya terlihat oleh pemilik
-- konten di web: tidak tampil di beranda, pustaka, pencarian, sitemap, sampul Open Graph, dan URL langsungnya 404
-- untuk tamu & pembaca. Engine tidak terpengaruh (pipeline tetap menerbitkan seperti biasa).

ALTER TABLE series ADD COLUMN IF NOT EXISTS is_private boolean NOT NULL DEFAULT false;
