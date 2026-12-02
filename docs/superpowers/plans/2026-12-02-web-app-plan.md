# Rencana kerja web app (dari desain 2026-12-02-web-app-design.md)

Versi saat rencana dibuat: Next.js 16.4, Better Auth 1.7, Drizzle 0.45, Tailwind 4.3, @neondatabase/serverless 1.2,
Node 24. Setiap tahap: kode ≤500 baris/file, tes, audit keamanan bila menyentuh data, catatan di desain.

| Tahap | Isi | Selesai bila |
|---|---|---|
| **W1a** DB | Branch Neon `dev`; role `pt_web`; migrasi `0002` (skema `auth` Better Auth + plugin username/admin, `users.auth_user_id`, `users.email` boleh kosong, `series.synopsis`, `favorites`, `worker_heartbeat`, grant `pt_web`) | `pt db migrate` sukses di `dev`; tes skema sementara lulus |
| **W1b** Engine | Job `request` (add_urls, import_zip, retry) dijalankan worker lewat `pt.actions`; penanda bangun di storage (cek ±30 dtk saat idle); detak worker | tes integrasi baru lulus; job dari SQL diproses worker |
| **W2** Fondasi web | `web/` Next.js (App Router, TS strict, Tailwind), Drizzle skema cermin, Better Auth (username+admin, tanpa daftar publik), login + ganti sandi pertama, penjaga sesi & peran, skrip akun owner pertama | login owner/reader di `dev`; `/admin` menolak reader |
| **W3** Area baca | beranda (lanjutkan + update), pustaka + cari, seri (sampul/sinopsis otomatis, favorit), reader (presigned ±1 jam, EN/ID, prev/next, simpan posisi), favorit, riwayat | dicoba di browser (ukuran HP) dengan ch-15/16/18 |
| **W4** Area pengelola | tambah link, impor zip (presigned PUT + CORS), status + ulangi + worker hidup, edit seri (judul/sinopsis/sampul/glosarium), akun (buat/nonaktif/reset), biaya | alur tempel link → terbit tampil di web |
| **W5** Rilis | audit keamanan menyeluruh, e2e Playwright di `dev`, deploy Vercel (pemilik login Vercel), migrasi `production`, role & env produksi | pemilik + teman bisa login & membaca dari HP |
