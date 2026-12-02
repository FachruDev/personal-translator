# Rancangan Worker `pt` (engine v4)

> Status: **rancangan, belum dibangun.** Dokumen pendamping [PROJECT_BRIEF.md](../PROJECT_BRIEF.md) (roadmap no. 1).
> Semua aturan di brief §10 tetap berlaku. Tahap 2–6 engine (RT-DETR, LaMa, GLM, polish, render) **tidak diubah
> perilakunya**: yang berubah hanya cara dijalankan, diantrekan, dan tempat menyimpan hasilnya.

## 0. Ringkasan keputusan

| # | Keputusan | Alasan singkat |
|---|---|---|
| D1 | Satu paket Python `pt` di `engine/`, dipakai oleh CLI, worker, dan MCP | Sekarang logika tersebar di `collector/` + `colab/` + tool MCP dengan state di file JSON |
| D2 | **Neon Postgres = sumber kebenaran** status; antrean job memakai `SELECT … FOR UPDATE SKIP LOCKED` + lease | Web Next.js bisa membuat job dan membaca status tanpa menghubungi PC |
| D3 | **Neon Object Storage (bucket `storage-private`) = sumber kebenaran gambar**; folder lokal hanya cache | Web membaca langsung; Google Drive berhenti dipakai |
| D4 | Pertukaran data dengan Kaggle **lewat Object Storage + URL presigned**, bukan unggah dataset Kaggle | Menghapus unggah dataset ±3 mnt + tunggu dataset siap + unduh output; jalur dataset lama jadi cadangan |
| D5 | Banyak chapter = **satu run Kaggle** (`gpu_batches`), satu batch berjalan pada satu waktu | Sekali boot mesin; kernel slug tunggal |
| D6 | Prompt, format ID `<hal>-<n>`, batch 20 area/8 halaman, polish, render **dibekukan**; dijaga tes regresi ch-15/16 | Kualitas 9/10 tidak boleh turun (brief §10.6) |
| D7 | Cache terjemahan pindah ke tabel `regions` dengan **kunci stabil per kotak** (bukan urutan) | Cache lama `"<hal>-<n>"` bisa salah pasang kalau deteksi diulang |
| D8 | Skema DB dimiliki repo ini sebagai **file SQL bernomor** (`db/migrations/`); Next.js membaca lewat tipe hasil introspeksi | Satu sumber skema untuk Python dan TypeScript |
| D9 | Worker = proses latar ringan di PC (`pt worker`), poll adaptif agar compute Neon bisa tidur | Tidak ada koneksi masuk ke PC; hemat compute Neon |

## 1. Kondisi Neon saat ini (dicek 2 Des 2026)

- Proyek **`personal-translate`** (`ancient-butterfly-03595894`, Singapura), satu branch `production`
  (`br-raspy-math-bi6hu0ra`) — inilah yang dirujuk `DATABASE_URL`, `AWS_ENDPOINT_URL_S3`, dan AI Gateway di `.env`.
- Database `neondb` **masih kosong** (belum ada tabel).
- Bucket: `storage-private` (privat) dan `storage-public` (baca publik). Gambar komik **wajib** di `storage-private`
  (brief §10.5). `storage-public` tidak dipakai engine.
- Proyek `ryucode` (yang sempat disebut di chat) berisi aplikasi lain — **jangan dipakai** untuk project ini.

Usulan: buat branch `dev` dari `production` untuk pengembangan dan tes migrasi; `.env` lokal menunjuk ke `dev`
sampai fase 3 selesai. (Branch Neon tidak menambah layanan berbayar baru, tetapi tetap memakai kuota proyek.)

## 2. Struktur repo target

```
personal-translator/
├─ engine/                    paket Python `pt` (pyproject.toml, python>=3.11)
│  └─ pt/
│     ├─ config.py            baca pt.toml + .env (nilai rahasia tidak pernah dicetak)
│     ├─ db.py                koneksi psycopg 3, helper transaksi, claim job
│     ├─ storage.py           S3 (boto3) ke Neon Object Storage: put/get/presign/exists
│     ├─ workdir.py           cache lokal per chapter (boleh dihapus kapan saja)
│     ├─ models.py            dataclass: Series, Chapter, Page, Region, Job, Batch
│     ├─ collect/
│     │  ├─ browser.py        Playwright persistent profile, scroll-collect JS, unduh (dari core.py)
│     │  ├─ adapters/         base.py (Protocol), comix.py, generic.py, zipimport.py
│     │  └─ urls.py           parse_chapter_url, slugify
│     ├─ detect/
│     │  ├─ stage1.py         RT-DETR + LaMa (pindahan colab/stage1.py, isi tidak diubah)
│     │  ├─ kaggle.py         backend Kaggle: bangun manifest, push kernel, pantau
│     │  ├─ kernel_runner.py  kode yang berjalan DI Kaggle (unduh via presigned, proses, unggah)
│     │  └─ colab.py          backend manual: siapkan notebook + manifest, tunggu hasil di storage
│     ├─ translate/
│     │  ├─ llm.py            PROVIDERS, call_glm, polish, deteksi kuota/blocked (dari glm_stage.py)
│     │  ├─ prompts.py        SYSTEM, POLISH_SYSTEM, CATEGORIES — DIBEKUKAN (D6)
│     │  ├─ regions.py        page_regions, kunci stabil, batching
│     │  └─ render.py         layout_rects, render_page, font
│     ├─ pipeline.py          satu fungsi per tahap: collect/detect/translate/publish(chapter)
│     ├─ worker.py            loop antrean, lease, retry, batasan paralel per jenis job
│     ├─ cli.py               perintah `pt …`
│     └─ mcp_server.py        tool MCP tipis yang memanggil fungsi yang sama dengan CLI
│  └─ tests/                  unit + regresi kualitas (lihat §10)
├─ db/migrations/             0001_init.sql, 0002_….sql (diterapkan `pt db migrate`)
├─ web/                       Next.js (roadmap no. 2, belum)
├─ colab/translate.ipynb      cadangan manual, diperbarui agar memakai pt.detect.stage1
├─ legacy/                    collector/*.py, colab/pipeline.py lama — dihapus setelah fase 4
├─ PROJECT_BRIEF.md, docs/worker-design.md
└─ setup.ps1                  pasang venv engine, Playwright, daftarkan MCP `pt`
```

## 3. Alur dan state machine

### 3.1 Status chapter

```
queued → collecting → collected → detecting → detected → translating → translated → publishing → published
                ↘ needs_verification (Cloudflare; menunggu pemilik)            
   setiap tahap ↘ failed (retry habis) | paused (kuota/sementara) | blocked (key/model/konfigurasi salah)
```

`chapters.status` adalah ringkasan untuk web. Yang menggerakkan pekerjaan adalah tabel `jobs`.

### 3.2 Jenis job

| kind | Unit | Dikerjakan oleh | Hasil | Job berikutnya |
|---|---|---|---|---|
| `collect` | 1 chapter | worker (browser, PC) | `raw/*.webp` di storage + baris `pages` | `detect` |
| `detect` | 1 chapter, **dieksekusi berkelompok** | batch runner → Kaggle | `clean/*.webp` + `det.json` di storage | `translate` |
| `translate` | 1 chapter | worker (HTTP ke Neon AI Gateway) | `regions` terisi (tr, cat), polish | `publish` |
| `publish` | 1 chapter | worker | `out/*.webp` di storage, `pages.out_key`, status `published` | — |

Render (menempel teks) ada di `publish` supaya **render ulang** (mis. ganti font/layout) cukup menjadwalkan ulang
`publish` tanpa memanggil GLM lagi.

### 3.3 Klaim job dan pemulihan

```sql
-- klaim satu job yang siap
UPDATE jobs SET status='running', attempts=attempts+1, locked_by=$worker, locked_until=now()+interval '15 min',
                started_at=now()
WHERE id = (SELECT id FROM jobs
            WHERE status='queued' AND kind = ANY($kinds) AND run_after <= now()
            ORDER BY priority DESC, created_at
            FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING *;
```

- Selama berjalan, worker memperpanjang `locked_until` (heartbeat tiap 1 mnt).
- Job `running` yang `locked_until`-nya lewat (PC mati, proses crash) dikembalikan ke `queued` saat worker start.
- Semua tahap **idempoten**: tahap mengecek hasil yang sudah ada (objek storage, baris `regions` berstatus
  terjemah) dan hanya mengerjakan sisanya. Ini meneruskan perilaku cache GLM sekarang.

### 3.4 Klasifikasi error

| Kelas | Contoh | Tindakan |
|---|---|---|
| sementara | timeout, HTTP 5xx, 429 per menit | retry, `run_after = now() + backoff` (1, 4, 15 mnt), maks 5 kali → `failed` |
| kuota | kuota harian habis | `paused`, `run_after` = pergantian hari UTC |
| blocked | HTTP 400–404, key salah, model tidak ada | `blocked`, tidak diulang; tampil di web/MCP dengan petunjuk |
| verifikasi | halaman Cloudflare | `needs_verification`; pemilik menjalankan `pt verify <domain>` (browser tampil, klik sekali) lalu job diulang |
| per chapter | adapter tidak menemukan gambar | `failed` dengan pesan; chapter lain tetap jalan |

Pesan error selalu disaring dari nilai secret (aturan brief §10.4) — satu fungsi `redact()` di `config.py`.

### 3.5 Paralelisme di worker

Satu proses, thread pool per jenis job:

| kind | maks paralel | alasan |
|---|---|---|
| `collect` | 1 | satu profil browser persistent tidak bisa dibuka dua kali |
| `detect` (batch) | 1 | satu kernel Kaggle per waktu |
| `translate` | 2 | batas permintaan per menit gateway; bisa dinaikkan lewat config |
| `publish` | 2 | ringan (render + unggah) |

Contoh 10 link: chapter 1 selesai collect → menunggu batch; collect chapter 2–10 tetap jalan berurutan;
batch Kaggle berangkat (lihat §4.2) → hasil datang → `translate` dua chapter sekaligus → `publish`.

## 4. Stage 1 di Kaggle lewat Object Storage (D4, D5)

### 4.1 Pertukaran data

```
worker (PC)                                Neon Object Storage                  Kaggle kernel (GPU T4)
1. raw sudah ada di storage (dari collect)
2. tulis batches/<id>/manifest.json  ───▶  manifest berisi URL presigned:
   (presigned GET raw, PUT clean/det)       GET raw/*, PUT clean/*, PUT det.json
3. push kernel; kode kernel hanya
   berisi 1 URL presigned ke manifest ───────────────────────────────────────▶  4. unduh manifest + raw
                                                                                5. stage1 (kode sama persis)
                                         ◀───────────────────────────────────  6. PUT clean/*.webp, det.json,
                                                                                   batches/<id>/result.json
7. pantau status kernel; begitu result.json
   ada, tandai chapter `detected`
```

- Kode kernel = `kernel_runner.py` + `stage1.py` digabung jadi satu file script (Kaggle script kernel = satu file).
  Kodenya tidak memuat secret; satu-satunya kredensial adalah URL presigned berumur pendek (usul: 6 jam).
- Bonus: gambar mentah sudah di storage untuk toggle EN/ID di web, jadi tidak ada unggah ganda.
- **Terbukti di spike fase 0 (2 Des 2026, `spikes/phase0_storage.py`, sampel ch-16: 82 file, 8,8 MB):**

  | Uji | Hasil |
  |---|---|
  | Presigned GET/PUT (boto3, `addressing_style=path`, SigV4) tanpa kredensial | ✅ 200, isi identik, `Content-Type` tersimpan |
  | URL kedaluwarsa / tanda tangan diubah / dipakai untuk key lain / tanpa tanda tangan | ✅ semua 403 |
  | PC → storage, unggah 82 file paralel 8 | **2,4 dtk** (3,6 MB/dtk); bandingkan unggah dataset Kaggle ±3 mnt |
  | PC ← storage, unduh presigned paralel 8 | 2,6 dtk (3,4 MB/dtk) |
  | Kernel Kaggle (internet on) ← storage, unduh 82 file | **6,0 dtk** (1,5 MB/dtk) |
  | Kernel Kaggle → storage, PUT 82 file | **6,1 dtk** (1,5 MB/dtk), 82/82 ukuran cocok |
  | Kernel push → selesai (CPU, tanpa pip install) | ±30 dtk |

  Catatan: jam PC ±5 dtk lebih cepat dari server storage; masa berlaku URL dibuat jam-an, jadi tidak berpengaruh.
  Uji kernel memakai CPU; mesin GPU memakai jaringan Kaggle yang sama — diukur ulang saat fase 3.
  **Keputusan D4 dipakai.** Jalur cadangan dataset Kaggle (`build_bundle` → `detect/kaggle_dataset.py`) tetap
  disimpan tetapi tidak lagi jalur utama.

### 4.2 Kapan batch berangkat

Batch runner (di dalam worker) memeriksa job `detect` yang `queued`:

1. Tidak ada batch `running` (satu kernel per waktu).
2. Salah satu terpenuhi:
   - tidak ada job `collect` yang `queued/running` (semua link sudah diambil), **atau**
   - job `detect` tertua sudah menunggu ≥ `batch_wait` (usul 5 mnt), **atau**
   - jumlah halaman antre ≥ `batch_max_pages` (usul 1.000; ±18 mnt GPU dengan laju ch-16).
3. Ambil job `detect` sebanyak-banyaknya sampai `batch_max_pages`, buat baris `gpu_batches`, tandai job `running`.

Pantauan kernel memakai `kernels_status` tiap 30 dtk saat ada batch berjalan. Kernel gagal → semua chapter di
batch kembali `queued` (attempt +1); chapter yang sudah punya `result` sukses tidak diulang.

`gpu_seconds` per batch dicatat ke `usage` (kuota Kaggle ±30 jam/minggu bisa dipantau dari web).

### 4.3 Colab (cadangan manual)

`pt detect --backend colab <chapter…>` membuat manifest yang sama dan mencetak satu URL presigned. Notebook
`colab/translate.ipynb` cukup ditempeli URL itu → menjalankan `kernel_runner` yang sama. Worker mendeteksi
`result.json` di storage dan melanjutkan seperti biasa.

## 5. Stage 2 dan kunci region stabil (D6, D7)

- `page_regions()` tetap menghasilkan urutan baca dan ID prompt `"<hal>-<n>"` **persis seperti sekarang**, supaya
  prompt yang dikirim ke GLM identik byte-per-byte (diuji, §10).
- Penyimpanan memakai kunci stabil: `region_key = <idx halaman>:<label>:<x0>,<y0>,<x1>,<y1>` dari kotak deteksi.
  Label ikut dalam kunci karena NMS hanya menggabungkan kotak berlabel sama: ch-15 hal. 61 punya kotak identik
  sebagai `text_bubble` dan `text_free` (ditemukan saat impor fase 1).
  Saat menerjemahkan, region yang `region_key`-nya sudah punya terjemahan dilewati (pengganti `glm_cache.json`).
  Bila deteksi diulang dan kotak berubah, hanya kotak baru yang diterjemahkan — tidak ada salah pasang.
- Konteks antar batch (`context[-10:]`) dan glosarium (`series.glossary`) dikirim sama seperti sekarang.
- Polish: perilaku sama. Satu perbaikan kecil: chunk yang gagal total **tidak** ditandai `polished`
  (saat ini tetap ditandai), sehingga bisa diulang.
- Pemakaian token per permintaan dicatat ke `usage` (provider, model, token, biaya).

## 6. Skema database (draf `0001_init.sql`)

```sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email text UNIQUE NOT NULL, name text, created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE series (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id),
  slug text NOT NULL, title text NOT NULL,
  source_lang text NOT NULL DEFAULT 'en', target_lang text NOT NULL DEFAULT 'id',
  cover_key text, glossary jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_id, slug)
);

-- satu seri bisa punya slug berbeda di tiap situs (comix: "5zy1m-…", toonz: "the-secret-…")
CREATE TABLE series_sources (
  series_id uuid NOT NULL REFERENCES series(id) ON DELETE CASCADE,
  site text NOT NULL, source_slug text NOT NULL,
  PRIMARY KEY (site, source_slug, series_id)
);

CREATE TABLE chapters (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  series_id uuid NOT NULL REFERENCES series(id) ON DELETE CASCADE,
  owner_id uuid NOT NULL REFERENCES users(id),
  number numeric NOT NULL, title text,
  source_url text, source_site text,
  status text NOT NULL DEFAULT 'queued', error text,
  page_count int, meta jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz,
  UNIQUE (series_id, number)
);

CREATE TABLE pages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  chapter_id uuid NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  idx int NOT NULL, width int, height int, bytes int,
  raw_key text NOT NULL, clean_key text, out_key text,
  UNIQUE (chapter_id, idx)
);

CREATE TABLE regions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  page_id uuid NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
  region_key text NOT NULL,              -- "<idx>:<label>:<x0>,<y0>,<x1>,<y1>" (D7)
  ord int NOT NULL,                      -- urutan baca di halaman (n pada ID prompt)
  bbox int[] NOT NULL, bubble_bbox int[], label text NOT NULL, score real,
  category text, source_text text, translated_text text, translated_before_polish text,
  polished boolean NOT NULL DEFAULT false, translate boolean,
  model text, updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (page_id, region_key)
);

CREATE TABLE gpu_batches (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id),
  backend text NOT NULL,                 -- kaggle | kaggle_dataset | colab
  status text NOT NULL DEFAULT 'preparing', -- preparing|running|done|failed
  kernel_version int, page_count int, gpu_seconds real, error text,
  created_at timestamptz NOT NULL DEFAULT now(), started_at timestamptz, finished_at timestamptz
);

CREATE TABLE jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id),
  chapter_id uuid REFERENCES chapters(id) ON DELETE CASCADE,
  batch_id uuid REFERENCES gpu_batches(id),
  kind text NOT NULL,                    -- collect|detect|translate|publish
  status text NOT NULL DEFAULT 'queued', -- queued|running|done|failed|paused|blocked|needs_verification
  priority int NOT NULL DEFAULT 0, attempts int NOT NULL DEFAULT 0, max_attempts int NOT NULL DEFAULT 5,
  payload jsonb NOT NULL DEFAULT '{}', error text,
  run_after timestamptz NOT NULL DEFAULT now(),
  locked_by text, locked_until timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), started_at timestamptz, finished_at timestamptz
);
CREATE INDEX jobs_ready ON jobs (kind, run_after) WHERE status = 'queued';
CREATE UNIQUE INDEX jobs_one_active ON jobs (chapter_id, kind) WHERE status IN ('queued','running');

CREATE TABLE job_events (                -- log ringkas per job untuk web/MCP (pengganti .kaggle-job.log)
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_id uuid REFERENCES jobs(id) ON DELETE CASCADE, batch_id uuid REFERENCES gpu_batches(id),
  level text NOT NULL DEFAULT 'info', message text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE usage (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  owner_id uuid NOT NULL REFERENCES users(id),
  job_id uuid REFERENCES jobs(id) ON DELETE SET NULL, batch_id uuid REFERENCES gpu_batches(id),
  provider text NOT NULL, model text,
  input_tokens int, output_tokens int, gpu_seconds real, cost_usd numeric(10,5),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE reading_progress (
  owner_id uuid NOT NULL REFERENCES users(id),
  chapter_id uuid NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  page_idx int NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, chapter_id)
);

CREATE TABLE schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now());
```

Catatan:
- Perbedaan dari brief §8: tambah `series_sources`, `gpu_batches`, `job_events`, `regions.region_key/ord/bubble_bbox`,
  `chapters.meta/published_at`, `pages.bytes`. Kolom `status` sengaja `text` (bukan enum) agar status baru tidak
  butuh migrasi.
- Tabel auth web (sesi, akun) dibuat nanti oleh sisi Next.js di migrasi terpisah, bukan sekarang.
- Satu baris `users` untuk pemilik dibuat oleh `pt init` (email dari `PT_OWNER_EMAIL`).

## 7. Object Storage dan cache lokal

Kunci (bucket `storage-private`):

```
{owner_id}/{series_slug}/{chapter_number}/raw/{NNN}.webp
{owner_id}/{series_slug}/{chapter_number}/clean/{NNN}.webp
{owner_id}/{series_slug}/{chapter_number}/out/{NNN}.webp      ← hasil terjemahan (brief menyebutnya id/)
{owner_id}/{series_slug}/{chapter_number}/det.json
{owner_id}/batches/{batch_id}/manifest.json | result.json
```

- `chapter_number` ditulis seperti di DB (`15`, `15.5`). Penamaan `out/` dipilih agar tidak rancu dengan kolom `id`.
- Web mengambil gambar lewat URL presigned (dibuat server Next.js) — bucket tidak pernah publik.
- Cache lokal `WORK_DIR` (usul default `%LOCALAPPDATA%\personal-translator\work\…`) berisi salinan yang sedang
  dikerjakan; aman dihapus. PDF tidak lagi dibuat otomatis (`pt export pdf <chapter>` bila perlu).

## 8. Worker, poll, dan compute Neon (D9)

- Compute Neon tidur setelah ±5 menit tanpa query (pengaturan default proyek). Worker yang poll tiap beberapa
  detik akan membuatnya menyala terus.
- Poll adaptif: **5 dtk** selama ada job/batch aktif; setelah antrean kosong, **10 mnt** (bisa diatur). Akibatnya
  link yang ditempel di web baru diambil paling lambat ±10 menit kemudian. Dari CLI/MCP, `pt add` langsung
  "membangunkan" worker lewat file sinyal lokal, jadi tanpa jeda.
- Menjalankan worker: `pt worker` sebagai proses latar. Usul: Windows Task Scheduler "saat logon", dengan file
  kunci (PID) supaya tidak ada dua worker. MCP/CLI menyalakannya bila belum berjalan.

## 9. Antarmuka

**CLI**

| Perintah | Fungsi |
|---|---|
| `pt init` | cek `.env`, terapkan migrasi, buat user pemilik |
| `pt db migrate` | terapkan `db/migrations/*.sql` yang belum ada |
| `pt add <url…> [--series S] [--from-zip file]` | buat chapter + job `collect` (zip: langsung `collected`) |
| `pt worker [--once]` | jalankan antrean (`--once`: proses sampai kosong lalu keluar) |
| `pt status [chapter]` | ringkasan status, job aktif, error, biaya |
| `pt retry <chapter> [--from collect\|detect\|translate\|publish]` | jadwalkan ulang dari tahap tertentu |
| `pt verify <domain>` | buka browser tampil untuk lolos Cloudflare sekali |
| `pt glossary edit <series>` | edit glosarium (jsonb) |
| `pt compare <chapter> --pages … --model …` | pengganti `glm_compare` |
| `pt import-library <dir>` | impor library lama (Drive: ch-15, ch-16) ke DB + storage |
| `pt export pdf <chapter>` | PDF opsional |

**MCP** (`mcp_server.py`, server `personal-translator` diganti isinya): `add_chapters(urls)`, `status()`,
`retry(chapter, from_stage)`, `verify(domain)`, `compare(...)`, `glossary_get/set(series)`. Semua memanggil fungsi
yang sama dengan CLI; tidak ada logika di lapisan MCP.

**Web** (nanti): hanya `INSERT` ke `chapters` + `jobs` (kind `collect`) dan membaca tabel/storage.

## 10. Penjaga kualitas (D6)

1. **Snapshot prompt**: tes merekam isi permintaan GLM (teks + hash setiap potongan gambar) untuk ch-15 dan ch-16
   dari kode lama, lalu memastikan kode baru menghasilkan permintaan yang identik. Tidak memanggil API.
2. **Render ulang tanpa API**: dari `det.json` + `clean/` + `glm_cache.json` yang sudah ada, kode baru me-render
   ch-16 dan dibandingkan per piksel dengan `id/` lama (harus identik, toleransi 0).
3. Perubahan yang **sengaja** mengubah prompt/batch/polish tetap wajib dijalankan ulang di ch-15/16 dan
   dibandingkan berdampingan dengan versi sebelumnya sebelum dipakai (brief §10.6).
4. Unit test: `parse_chapter_url`, `select_page_images`, `page_regions`, `layout_rects`, kebijakan batch,
   klaim job + lease (pada branch Neon `dev`).

## 11. Fase pembangunan

| Fase | Isi | Selesai bila |
|---|---|---|
| 0. Spike ✅ | presigned GET/PUT Neon Storage dari PC **dan dari kernel Kaggle**; ukur kecepatan | selesai 2 Des 2026 — D4 dipakai (§4.1) |
| 1. Fondasi ✅ | `engine/` + pyproject, config/redact, db + migrasi `0001`, storage, `pt init`, `pt import-library`, `pt check` | selesai 2 Des 2026 — lihat §11.1 |
| 2. Pindah engine ✅ | collect/detect/translate/render ke modul `pt` tanpa ubah perilaku; tes §10.1–10.2 | selesai 2 Des 2026 — lihat §11.2 |
| 3. Antrean ✅ | `jobs`, worker, lease, retry, batch runner Kaggle via storage, `pt add/status/retry/verify` | selesai 2 Des 2026 — lihat §11.3 (uji dengan impor lokal; comix.to menunggu verifikasi pemilik) |
| 4. MCP & bersih-bersih ✅ | MCP baru, setup.ps1 baru, kode lama ke `legacy/`, README diperbarui | selesai 2 Des 2026 — lihat §11.4 (uji dari chat Claude setelah setup) |
| 5. Adapter situs | adapter `generic`, `zipimport`, adapter kedua (mis. toonz via `pt verify`) | 10 link dari ≥2 situs dalam satu `pt add` |

Setelah fase 4, web Next.js (roadmap no. 2) bisa dibangun di atas skema ini tanpa menyentuh engine.

### 11.1 Catatan hasil fase 1

- Migrasi `0001_init` diterapkan ke branch `production` proyek `personal-translate` (DB masih kosong dan khusus
  project ini). Branch `dev` (§12 no. 3) belum dibuat; perlu sebelum fase 3 menulis job uji ke DB.
- Pemilik: `PT_OWNER_EMAIL` (default `owner@localhost`), dibuat oleh `pt init`.
- `pt import-library "G:\My Drive\personal-translator\library"`: ch-15 (61 hal., 166 region) dan ch-16
  (82 hal., 194 region) → status `published`. 431 objek di `storage-private` (raw, clean, out, det.json).
- `pt check --against <library lama>`: 429 gambar identik sha256 dengan Drive; isi `regions` (kotak, kategori,
  teks asli, terjemahan, flag terjemah) identik dengan `translations.json` lama untuk kedua chapter.
- Koneksi DB memakai autocommit; perubahan atomik wajib dalam `with conn.transaction():`.
- Interpreter sementara: `collector\.venv` (Python 3.14) dengan `pip install -e engine`. Venv tersendiri
  untuk engine dibuat di fase 4 (setup.ps1 baru).
- Audit keamanan (aturan CLAUDE.md): TLS wajib (`sslmode=require`, `channel_binding=require`, S3 https), semua
  SQL berparameter, error disaring `redact()`, `.env` tidak pernah masuk riwayat git. Catatan: engine memakai role
  `neondb_owner`; web Next.js nanti WAJIB memakai role terpisah berhak minimal (baca + buat job).

### 11.2 Catatan hasil fase 2

- Modul baru: `pt.collect` (`urls`, `adapters` = pengganti `SITE_RULES`, `browser` = unduh ke memori),
  `pt.detect.stage1` (salinan persis `colab/stage1.py`), `pt.translate` (`prompts` dibekukan, `llm`, `glm`,
  `render`). Kode lama di `collector/` belum dihapus (masih dipakai MCP sampai fase 4).
- Tes regresi §10 lulus untuk ch-15 dan ch-16 (±4 mnt, tanpa API): setiap permintaan ke GLM identik byte per byte
  dengan kode lama (termasuk potongan gambar base64 dan tahap koreksi), cache hasil identik, render identik per
  piksel dengan kode lama, dan render ulang dari cache final identik per piksel dengan `id/` yang sudah terbit.
- Perubahan perilaku yang disengaja: (1) chunk koreksi yang gagal tidak ditandai `polished`; (2) pemakaian token
  per objek `Usage`; (3) pesan error HTTP penyedia disaring `redact()`; (4) gambar > 40 MB dari situs ditolak.
- Temuan: comix.to kini mengalihkan ke `/@waf/challenge` berjudul "Security check" yang tidak dikenali sebagai
  verifikasi, sehingga collector lama melapor "tidak ada gambar". Deteksi diperbaiki di `pt.collect.browser` dan
  `collector/core.py`. Uji ambil-ulang nyata ch-15 (`pt fetch … --show --compare …`) menunggu pemilik mengklik
  verifikasi sekali.
- Perintah baru: `pt fetch <url> --out DIR [--show] [--compare DIR]` (uji adapter tanpa menyentuh DB/storage).

### 11.3 Catatan hasil fase 3

- Modul: `pt.jobs` (klaim SKIP LOCKED, lease, klasifikasi error, retry), `pt.pipeline` (`intake`, `collect_stage`,
  `translate_stage`, `publish_stage`, `context`), `pt.detect` (`batch`, `kaggle_api`, `kernel_runner`),
  `pt.worker`, `pt.status`. Kernel baru: `<user>/personal-translator-stage1` (kernel lama `-run` tidak disentuh).
- Perintah: `pt add <url…>` / `pt add --from <folder|zip> --series S --chapter N`, `pt worker [--once]`,
  `pt status`, `pt retry <seri>/<nomor> --from <tahap>`, `pt verify <url>` (pemilik mengklik verifikasi sendiri).
- Branch Neon `dev` tidak dibuat: tes integrasi memakai **skema Postgres sementara** (`PT_DB_SCHEMA`, lewat
  endpoint langsung tanpa pooler) yang dibuat dan dihapus oleh tes — tanpa kredensial baru, data produksi utuh.
  Tes alur penuh lewat `Worker(once=True)` dengan storage/GPU/GLM tiruan: hasil `out/` identik per piksel dengan
  `id/` lama; translate ulang tidak memanggil GLM lagi.
- **E2E nyata** (impor ulang raw ch-15 + ch-16 sebagai seri `e2e-uji`, glosarium sama, satu batch):
  - push batch 4 dtk (manifest + kernel); kernel T4 268 dtk termasuk boot (deteksi+LaMa ±100 dtk/chapter);
  - translate ch-15 mulai saat ch-16 masih di GPU (hasil per chapter dibaca dari storage);
  - kotak deteksi **identik** dengan run asli (166/166, 194/194); terjemahan setara (GLM tidak deterministik;
    47/149 dan 73/172 balon sama persis, sisanya variasi kata, lihat `e2e-compare/`);
  - biaya GLM total $0,067 untuk 2 chapter (±$0,034/chapter, termasuk percobaan koreksi yang terpotong).
- Temuan & perbaikan saat e2e:
  1. Run pertama dibatalkan Kaggle (`cancel_acknowledged`, log kosong) → batch gagal, chapter diulang otomatis,
     run kedua sukses. Penyebab belum pasti (kemungkinan halaman kernel dibuka di mode Edit).
  2. Lewat Neon, GLM 5.3 Flash **reasoning menyala** (kode lama hanya mematikannya untuk openrouter/zai), jadi
     koreksi 120 balon terpotong di 13.200 token tanpa isi. Perbaikan: `max_tokens` digandakan otomatis saat
     `finish_reason=length` (prompt tidak berubah). Mematikan reasoning = keputusan kualitas pemilik (uji banding).
  3. Neon memutus koneksi yang menganggur ±4 mnt (`SSL error: unexpected eof`) → `db.LiveConn` menyambung ulang
     otomatis; kegagalan mencatat status tidak lagi meninggalkan job `running` tanpa penanganan.
  4. `pt worker --once` kini menunggu percobaan ulang yang terjadwal ≤20 mnt, bukan langsung keluar.
- Audit keamanan: URL presigned (tanda tangan/kredensial) disaring dari semua pesan error (`redact`); kernel hanya
  mendapat URL GET/PUT per objek berumur 12 jam (tidak bisa list/hapus); kernel privat; impor zip memakai nama
  berkas hanya untuk urutan (tidak ada zip-slip) dan membatasi 40 MB per gambar; kolom SQL dinamis hanya dari
  daftar tetap; nama skema uji divalidasi.

### 11.4 Catatan hasil fase 4

- `pt.actions`: aksi bersama CLI dan MCP (add, import, retry, verify, library, glosarium). `pt.mcp_server`:
  9 tool tipis di atasnya; worker latar dinyalakan otomatis (`worker.start_background`, tanpa jendela, log di
  `<data>/worker.log`), berhenti rapi lewat `pt worker --stop` / tool `worker_control`.
- Konfigurasi non-rahasia pindah ke `config/engine.json`; data lokal PC ke `%LOCALAPPDATA%\personal-translator`
  (`browser-profile` — disalin dari `collector/.browser-profile` agar cookie verifikasi tetap — `fonts`, `work`,
  `colab`). Tidak ada lagi state engine di file JSON repo atau Google Drive.
- Mode berpikir GLM: `config/engine.json` `"reasoning"` (bawaan: default), per chapter `pt add --reasoning` /
  `pt retry --from translate --reasoning low --fresh` (`--fresh` mengosongkan terjemahan lama, kalau tidak
  terjemahan di DB dipakai ulang sebagai cache).
- Backend GPU dipilih lewat `"gpu_backend"`: `kaggle` (otomatis) atau `colab` (manual: worker menulis
  `colab_run.py`, notebook `colab/translate.ipynb` menjalankannya; hasil dideteksi lewat storage).
- `setup.ps1` baru: `engine/.venv`, Chromium, salin data lokal lama, `pt init`, daftar MCP
  (`python -m pt.mcp_server`); `-Autostart` mendaftarkan worker di Task Scheduler (opsional, belum dijalankan).
- Kode lama dipindah ke `legacy/` (bukan dihapus) karena tes regresi membandingkan dengannya.
- Audit keamanan: MCP hanya memanggil aksi tervalidasi (glosarium: kunci/tipe/ukuran; opsi chapter: daftar tetap;
  URL hanya http/https); proses worker dijalankan tanpa shell dengan argumen tetap; impor folder kini juga
  membatasi 40 MB per gambar; config Claude tidak memuat secret (`.env` dibaca saat runtime); skrip Colab berisi
  URL presigned 12 jam (diperingatkan di notebook, disimpan di folder data lokal).

## 12. Keputusan yang masih perlu pemilik

1. **Jeda poll saat idle** (§8): 10 menit (hemat compute Neon) atau lebih cepat (link dari web lebih cepat diambil,
   compute lebih sering menyala)?
2. **Worker otomatis saat logon** lewat Task Scheduler, atau dinyalakan manual/oleh MCP saja?
3. **Branch Neon `dev`** untuk pengembangan — setuju dibuat?
4. **Menyimpan `clean/` di storage**: perlu untuk render ulang tanpa Kaggle. Ukuran nyata ch-16: raw 8,5 MB,
   clean 9,1 MB, hasil 9,5 MB, jadi `clean/` menambah sekitar sepertiga dari total ±27 MB per chapter.
   Usul: simpan.
