# Desain Web App personal-translator (baca + pengelola)

> Status: **draf untuk disetujui pemilik**. Dokumen pendamping: [PROJECT_BRIEF.md](../../../PROJECT_BRIEF.md) (roadmap
> no. 2), [docs/worker-design.md](../../worker-design.md) (engine). Aturan [CLAUDE.md](../../../CLAUDE.md) berlaku:
> modular, maks 500 baris per file, best practice Next.js, audit keamanan tiap fitur data/keamanan.

## 1. Tujuan dan alasan

Pemilik ingin **membaca komik hasil terjemahan di HP lewat web**, dan **menambah chapter baru dari web** (bukan
hanya lewat chat Claude). Teman-teman pemilik juga ikut membaca. Engine (worker Python di PC) sudah selesai;
web hanya membaca data hasil engine dan membuat permintaan kerja untuk worker.

Ukuran keberhasilan: pemilik dan teman membuka satu alamat web di HP, login, langsung "lanjutkan membaca";
pemilik menempel beberapa link dari HP lalu chapter muncul di beranda setelah diproses, tanpa membuka PC/chat.

## 2. Keputusan pemilik (dari diskusi)

| Topik | Keputusan |
|---|---|
| Mode | Online saja (tanpa PWA/unduh offline) |
| Pembaca | Pemilik + teman; **semua seri** terlihat oleh semua akun, seperti web komik umum |
| Akun | **Hanya lewat pemilik** (undang/buatkan); **tidak ada pendaftaran terbuka** |
| Pemisahan | "App engine" (pengelola, hanya pemilik) dibedakan dari "app baca" |
| Pendekatan | **A — satu aplikasi Next.js, dua area** (baca + `/admin`), satu login, peran owner/reader |
| Fitur | Set standar di §4 disetujui apa adanya; komentar/rating/notifikasi **tidak** di versi pertama |
| Pengelolaan | Pemilik **tidak mau mengelola konten manual**: hasil engine otomatis muncul di web; pemilik cukup menempel link |

## 3. Non-goal dan anti-goal

- Non-goal: situs publik/katalog terbuka, pendaftaran mandiri, mode offline, aplikasi native, menjalankan AI di web,
  komentar/rating/notifikasi (nanti).
- **Anti-goal** (gagal walau "jalan"): konten bisa diakses tanpa login (gambar bucket publik, URL gambar abadi,
  halaman tanpa cek sesi); teman bisa membuka/menjalankan aksi pengelola; secret engine (`neondb_owner`, kunci
  AI Gateway, token Kaggle) ada di server web; web menurunkan kualitas terjemahan (web tidak menyentuh pipeline).

## 4. Fitur versi pertama

**Area baca** (semua akun, wajib login)
- **Beranda**: "Lanjutkan membaca" (chapter terakhir per akun + posisi) dan "Update terbaru" (chapter `published`
  terbaru).
- **Pustaka**: kartu sampul semua seri + **pencarian judul**.
- **Halaman seri**: sampul, judul, sinopsis, daftar chapter (tanda sudah dibaca), tombol **Favorit**.
- **Reader**: gulir vertikal mobile-first, gambar dimuat bertahap (lazy), tombol **EN/ID** (raw ↔ out), chapter
  sebelum/berikutnya, posisi baca tersimpan otomatis (halaman terakhir yang terlihat).
- **Favorit** dan **Riwayat** per akun.

**Area pengelola** `/admin` (hanya peran `owner`)
- **Tambah**: tempel banyak link sekaligus (+ pilihan mode berpikir), **impor zip** (unggah dari HP/PC).
- **Status**: daftar chapter beserta tahap (antre/diproses/terbit/error), error terakhir, tombol **Ulangi** (dari
  tahap tertentu, opsi `fresh`), status batch GPU, apakah worker terlihat hidup.
- **Seri** (opsional — semua punya nilai otomatis): ubah judul tampilan, **sinopsis** (default: catatan glosarium),
  **sampul** (default: halaman pertama chapter terbit pertama), **glosarium**. Seri & chapter baru muncul di area
  baca begitu engine menandainya `published`, tanpa langkah manual.
- **Akun**: buat akun teman (username + kata sandi sementara), nonaktifkan, reset kata sandi.
- **Biaya**: ringkasan biaya GLM per chapter/bulan dan detik GPU (dari tabel `usage`).

## 5. Pendekatan yang dipertimbangkan

| | A. Satu app, dua area (**dipilih**) | B. Dua app berbagi DB | C. Baca publik + pengelola lokal |
|---|---|---|---|
| Kelebihan | paling sederhana dibangun/di-hosting/dirawat; satu login; tambah chapter dari HP | pemisahan kode tegas | pengelola tak pernah di internet |
| Kekurangan | halaman pengelola ada di web yang sama (terkunci peran, dicek di server) | ±1,5× kerja, dua deploy & login | tidak bisa tambah chapter dari HP lewat web |

Dipilih A karena pemilik ingin cepat dan ingin menambah chapter dari HP; pemisahan "engine vs baca" diwujudkan
lewat peran + area UI, dengan setiap halaman/aksi `/admin` dicek peran di server.

## 6. Arsitektur

```
HP/PC browser ──HTTPS──▶ Next.js (hosting publik)
                          ├─ Server Components: baca Postgres (role pt_web), buat URL presigned gambar (±1 jam)
                          ├─ Server Actions: favorit, progres, aksi admin (cek peran), buat job 'intake'
                          └─ Better Auth: sesi, login username+password, plugin admin (buat/nonaktifkan akun)
                                   │                                   ▲
                                   ▼                                   │ baca/tulis
                          Neon Postgres  ◀──────────────────────────  worker Python di PC (engine)
                          Neon Object Storage (storage-private) ◀───  (collect, Kaggle, GLM, publish)
                                   ▲
                                   └── penanda "bangun" (objek kecil) ditulis web, dicek worker tiap ±30 dtk
```

### 6.1 Keputusan teknis (usulan builder awal — "keputusan saya", bisa dikoreksi pemilik)

- **Next.js App Router versi stabil terbaru**, TypeScript strict, **Tailwind CSS**, komponen UI ala shadcn/ui
  (kode komponen di repo). Data diambil di Server Components; mutasi lewat Server Actions; `"use client"` hanya
  untuk interaksi (toggle EN/ID, pelacak posisi baca, form). Struktur di `web/` (monorepo dengan `engine/`).
- **Auth: Better Auth** (pustaka, berjalan di dalam Next.js, data di Postgres — sama dengan yang dipakai proyek
  pemilik yang lain), plugin **username** (tanpa email/SMTP) dan **admin** (buat akun, peran, nonaktifkan),
  **pendaftaran publik dimatikan**. Akun teman dibuat pemilik dengan kata sandi sementara; wajib ganti saat
  login pertama. Rate limit login bawaan Better Auth aktif.
- **Database**: Drizzle ORM (tipe + kueri) di atas driver Neon serverless. **Skema tetap milik `db/migrations/*.sql`**
  (sumber tunggal untuk Python dan TS); skema Drizzle hanya cerminan tabel (tanpa migrasi Drizzle).
- **Gambar**: bucket tetap privat. Server membuat **URL presigned GET berumur ±1 jam** per halaman saat render
  reader (`@aws-sdk/s3-request-presigner`); `<img loading="lazy">` dengan `width/height` dari tabel `pages` agar
  tidak loncat. Tidak memakai optimasi gambar Next (gambar sudah WebP, dan URL berganti tiap render).
- **Hak akses DB web**: role Postgres baru **`pt_web`** (bukan `neondb_owner`): SELECT konten; INSERT/UPDATE terbatas
  (favorit, progres, job `request`, kolom seri yang boleh diubah admin: judul tampilan, sinopsis, sampul, glosarium);
  tanpa DDL/DELETE konten, tanpa UPDATE `jobs`/`chapters`/`regions`. Kredensial storage untuk web sebaiknya terpisah
  dari engine bila Neon mendukung kredensial per-akses.
- **Unggahan (zip, sampul) langsung ke storage**: browser mengunggah lewat URL presigned PUT yang dibuat server
  (perlu CORS bucket untuk origin web), lalu server action mengonfirmasi & membuat job. Tidak lewat badan request
  server (batas ukuran platform hosting) — *keputusan saya*.
- **Region**: hosting di Singapura (dekat Neon `ap-southeast-1`).

### 6.2 Perubahan yang dibutuhkan di engine/DB (migrasi `0002`)

1. **Akun**: tabel Better Auth (`user`, `session`, `account`, `verification`) di skema terpisah `auth`.
   **Better Auth adalah satu-satunya sumber kebenaran** untuk login, peran (`role`: `owner|reader`, plugin admin) dan
   status nonaktif (`banned`) — *keputusan saya*, agar tidak ada dua tabel yang bisa tidak sinkron. Tabel `users`
   engine hanya penghubung: ditambah `auth_user_id` (unik) dan `email` dibuat boleh kosong (pembaca memakai
   username). Akun owner dihubungkan ke baris `users` pemilik yang sudah ada (pemilik semua konten); `pt init`/skrip
   sekali jalan membuat akun owner pertama.
2. **Seri**: kolom `synopsis text`. Sampul: `cover_key` (sudah ada) — kosong = web memakai halaman pertama chapter
   pertama yang terbit (dipotong rasio kartu); unggahan admin disimpan di storage lalu `cover_key` diisi.
3. **Favorit**: tabel `favorites(user_id, series_id, created_at)`. **Riwayat/progres**: tabel `reading_progress`
   (sudah ada, per akun per chapter) + kolom `updated_at` dipakai untuk "lanjutkan membaca" dan riwayat.
4. **Job `request`** (jenis baru; *keputusan saya*): semua aksi pengelola yang mengubah pipeline dijalankan oleh
   worker lewat `pt.actions` (logika tunggal, sama dengan CLI/MCP), bukan disalin ke TypeScript. Payload:
   `{"action": "add_urls", "urls": [...], "reasoning": ...}`, `{"action": "import_zip", "key": <kunci storage>,
   "series": ..., "chapter": ..., "title"?, "site"?}`, `{"action": "retry", "chapter_id": ..., "stage": ...,
   "reasoning"?, "fresh"?}`. Hasil per item dicatat di `job_events` dan ditampilkan di `/admin`. Akibatnya `pt_web`
   cukup INSERT job `request`. **Impor zip = satu chapter per zip**; pemilik memilih seri yang ada atau mengetik
   seri baru + nomor chapter (sama dengan `pt add --from`).
5. **Penanda bangun**: web menulis objek kecil `"{owner}/control/wake"` ke storage saat membuat job; worker yang
   sedang menganggur mengecek objek ini tiap ±30 dtk (permintaan HEAD storage, **tidak** membangunkan compute
   Postgres). Hasil: link dari web mulai diproses dalam ±30 dtk, bukan sampai 10 menit; compute Neon tetap bisa
   tidur.
6. **Detak worker**: worker memperbarui baris kecil (mis. `worker_heartbeat`) saat aktif, supaya `/admin` bisa
   menampilkan "worker hidup/terakhir terlihat" dan memperingatkan bila PC mati.

## 7. Struktur `web/` (ringkas)

```
web/
├─ app/
│  ├─ (auth)/login/            login + ganti kata sandi pertama
│  ├─ (reader)/                beranda, pustaka, seri/[slug], baca/[slug]/[nomor], favorit, riwayat
│  └─ admin/                   tambah, status, seri/[slug], akun, biaya   (layout cek peran owner)
├─ components/                 ui/ (dasar), reader/, library/, admin/
├─ lib/                        db (drizzle + skema cermin), auth, storage (presign), queries/, actions/
└─ tests/                      unit (vitest) + e2e (Playwright, alur login→baca, admin→tambah)
```

## 8. Keamanan (wajib; diaudit saat fitur selesai)

- Setiap halaman dan Server Action memeriksa sesi; `/admin/**` dan aksi admin memeriksa `role = owner` **di server**
  (bukan hanya menyembunyikan menu).
- Gambar hanya lewat URL presigned berumur pendek untuk pengguna yang login; tidak ada objek publik.
- Masukan divalidasi (zod): URL hanya http/https, jumlah link per permintaan dibatasi, ukuran zip dibatasi,
  glosarium mengikuti kunci yang sama dengan engine.
- Secret web hanya: koneksi role `pt_web`, kredensial storage, secret Better Auth. Tidak ada kunci AI/Kaggle.
- Header keamanan dasar (CSP ketat untuk gambar dari endpoint storage), cookie sesi `httpOnly`/`secure`.
- Konten tetap privat (brief §10.5): tanpa indeks mesin pencari (`noindex`), tanpa halaman publik selain login.

## 9. Yang diserahkan ke builder

Rincian UI (warna, tipografi, komponen), bentuk kueri, pagination, cara pelacakan posisi baca di klien
(IntersectionObserver), format tampilan biaya, struktur test, dan detail grant role `pt_web` — selama mengikuti
§6–§8 dan aturan CLAUDE.md.

## 10. Keputusan pemilik setelah pengecekan builder

1. **Hosting: Vercel** (paket Hobby, region Singapura) — disetujui pemilik.
2. **Branch Neon `dev`** untuk pengembangan & tes web — disetujui pemilik. Migrasi `0002` dan tes end-to-end web
   dijalankan di `dev` dulu; `production` baru dimigrasi saat web siap dipakai.

## 11. Catatan pembangunan (2 Des 2026)

- **Selesai di branch `dev`** (W1–W4): migrasi `0002` (web/engine), `0003` (akun, skema `auth`), `0004` (rate limit
  login); role `pt_web` + `db/grants/pt_web.sql` (`pt db grants`); engine job `request`, penanda bangun di storage,
  `worker_heartbeat`; web `web/` (Next.js 16.4, Better Auth 1.7, Drizzle, Tailwind 4) dengan area baca dan
  pengelola lengkap. Diuji di browser (ukuran HP), 9 tes e2e Playwright, 13 unit test, 58 tes engine.
- **Alur web → worker terbukti**: tombol "Ulangi" di web → job `request` → worker `dev` → render ulang → terbit.
  Unggahan langsung browser → storage berfungsi (CORS Neon mengizinkan); ukuran unggahan ditandatangani.
- **Audit keamanan** (reviewer terpisah): tidak ada Critical/High. Semua temuan Medium & sebagian besar Low diperbaiki:
  open redirect via karakter kontrol (`safeNext` + tes), header keamanan + CSP statis (`next.config.ts`), SSRF
  (`assert_public_http_url` di engine: tolak IP/host lokal/port non-standar/DNS non-publik), zip bomb (ukuran
  ditandatangani, cek ukuran, batas jumlah/total/rasio, unduh streaming), ganti sandi wajib dalam satu aksi server,
  endpoint admin Better Auth yang tak dipakai dimatikan (`disabledPaths`), grant `pt_web` dipersempit + RLS job
  `request` diperketat, `server-only` di modul server, seri tanpa chapter terbit tidak terlihat, IP header Vercel.
  **Diterima (risiko rendah, dicatat)**: URL gambar presigned berlaku 1 jam (akun yang dinonaktifkan masih bisa
  memuat gambar yang sudah terbuka ≤1 jam); kredensial storage web = kredensial engine (Neon belum diuji untuk
  kredensial per-prefix); batas login per IP saja (tanpa kunci per username).
- **Insiden tes**: tes integrasi lama membuat skema `auth` kosong di produksi (migrasi `0003` memakai nama skema
  tetap). Sudah dihapus (0 baris) dan tes kini memindahkan `auth` ke skema sementara (`db.migrate(substitute=…)`).
- **Mode berpikir engine**: pemilik meminta `"reasoning": "medium"` (config/engine.json).
- **Belum (W5)**: migrasi produksi + role `pt_web` produksi, akun pemilik asli (`npm run create-owner`, diketik
  pemilik), deploy Vercel (login Vercel oleh pemilik, env produksi, region Singapura).
