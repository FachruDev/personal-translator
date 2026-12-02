# Personal Translator — Project Brief

> Dokumen ini untuk manusia **dan AI** (Claude Code, Cursor, Copilot, ChatGPT, dll.) yang membantu mengembangkan project ini. Baca seluruhnya sebelum mengubah kode. Bagian "Aturan yang tidak boleh dilanggar" wajib dipatuhi.

## 1. Ringkasan

Personal Translator adalah **mesin penerjemah komik otomatis** (manhwa/manga/manhua berbahasa Inggris → bahasa Indonesia) dengan pola **"terjemahkan dulu, baca belakangan"**.

Pengguna cukup menempelkan satu atau banyak link chapter (boleh dari situs berbeda). Sistem lalu otomatis:

1. mengambil semua gambar halaman dari situsnya,
2. mendeteksi dan menghapus teks asli di gambar,
3. membaca, menggolongkan, dan menerjemahkan teks dengan model vision-language,
4. mengoreksi terjemahan satu chapter penuh,
5. menempelkan terjemahan ke gambar,
6. mengunggah hasilnya ke storage + database,
7. menampilkannya di web pembaca komik pribadi (dibaca di HP).

Tolok ukur kualitas: **Tenjin Art** (memakai GLM 5.3 Flash). Hasil engine ini saat ini dinilai pemilik **9/10**, setara Tenjin.

## 2. Tujuan dan batasan

**Tujuan utama (sekarang):** pemilik bisa membaca komik terjemahan dengan nyaman, dengan langkah manual seminimal mungkin (idealnya: tempel link → tunggu → baca).

**Tujuan berikutnya (belakangan):** **engine/backend** dirapikan agar bisa menjadi **SaaS** (mirip Tenjin) atau **open source**. Web pembaca Next.js tetap aplikasi pribadi.

**Bukan tujuan:**
- Bukan situs publik yang menyebarkan scan komik. Library dan web pembaca bersifat privat (login).
- Bukan penerjemah real-time per balon saat membaca.
- Tidak menjalankan model AI di PC pemilik (keputusan pemilik). Model gambar berjalan di Kaggle (otomatis) atau Google Colab (manual, cadangan).

## 3. Status saat ini (Desember 2026)

Sudah terbukti end-to-end untuk *The Secret of the Partner Next to You* chapter 15 dan 16.

Ukuran nyata chapter 16 (82 halaman, 194 area teks):

| Tahap | Waktu |
|---|---|
| Unggah gambar ke Kaggle | 3 mnt 7 dtk |
| Kaggle: boot + install + deteksi + hapus teks (proses inti 87 dtk) | ±5–6 mnt |
| GLM membaca + menerjemahkan (11 permintaan) | 4 mnt 13 dtk |
| Koreksi seluruh chapter (8 balon diperbaiki) | 2 mnt 1 dtk |
| Susun gambar + PDF | ±40 dtk |
| **Total** | **±17 mnt** |

Biaya: **$0,0277 per chapter** (±Rp450; 36.769 token input + 44.317 token output, 13 permintaan ke Neon AI Gateway). Kaggle gratis (kuota GPU mingguan).

Hasil sementara masih disimpan di Google Drive (`G:\My Drive\personal-translator\library`). Web pembaca belum dibuat.

Riwayat kualitas: NLLB (6/10) → SEA-LION VL (7/10) → **GLM 5.3 Flash (9/10)**.

## 4. Arsitektur target

```
 ┌──────────────── PC pemilik (Windows) ────────────────┐
 │ Worker Python (tanpa model AI lokal)                 │
 │  - Collector: Playwright, profil browser tersimpan   │
 │  - Orchestrator: antrean job, status, retry, biaya   │
 │  - Stage 2: panggil GLM, koreksi, render teks        │
 │  - Publisher: unggah ke storage + tulis ke DB        │
 └───────┬──────────────────────┬───────────────────────┘
         │ kirim/ambil batch     │ HTTP (OpenAI-compatible)
         ▼                      ▼
 ┌───────────────────┐   ┌──────────────────────────┐
 │ Kaggle (GPU T4)   │   │ Neon AI Gateway          │
 │ Stage 1: RT-DETR  │   │ GLM 5.3 Flash            │
 │ + LaMa            │   └──────────────────────────┘
 │ (Colab = cadangan │
 │  manual)          │
 └───────────────────┘
         │ hasil (clean + det.json) kembali ke worker
         ▼
 ┌──────────────────────────────────────────────────────┐
 │ Neon Postgres (DATABASE_URL)  +  Neon Object Storage │
 │ series, chapters, pages, regions, jobs, usage        │   (S3-compatible)
 └───────────────────────────┬──────────────────────────┘
                             │ baca saja
                             ▼
 ┌──────────────────────────────────────────────────────┐
 │ Web pembaca Next.js (satu-satunya yang di-hosting     │
 │ publik): login, rak, daftar chapter, reader           │
 │ vertikal, toggle EN/ID, progres baca, form "tempel    │
 │ link" yang membuat job baru                           │
 └──────────────────────────────────────────────────────┘
```

Prinsip:
- **Collector tetap di PC pemilik.** Banyak situs komik memakai Cloudflare dan memblokir IP datacenter, jadi pengambilan gambar memakai browser + IP rumah.
- **Model gambar (Stage 1) tidak dijalankan di PC.** Default: Kaggle lewat API (bisa otomatis penuh). Google Colab tidak punya API resmi untuk menjalankan notebook otomatis, jadi hanya cadangan manual (`colab/translate.ipynb`).
- **Web tidak menjalankan AI apa pun.** Web hanya membaca DB + storage dan membuat baris job baru. Worker di PC yang mengambil job tersebut.
- **Semua komponen bisa diganti lewat konfigurasi** (penyedia GPU, penyedia LLM, storage), supaya engine kelak bisa jadi SaaS/open source tanpa mengubah web.

## 5. Alur otomatis yang dituju

1. Pemilik menempelkan N link chapter di web (atau lewat Claude/MCP, atau CLI `pt add <url...>`).
2. Web membuat satu baris `jobs` per chapter berstatus `queued`.
3. Worker di PC mengambil job dan menjalankan collector untuk setiap link. Situs dikenali dari domain lewat adapter; jika tidak dikenal, dipakai adapter generik. Hasil: `raw/*.webp`.
4. Worker mengumpulkan beberapa chapter dalam **satu batch Kaggle** (sekali unggah, sekali boot mesin), lalu memantau sampai selesai.
5. Untuk setiap chapter: GLM menerjemahkan → koreksi chapter → render → unggah gambar ke Object Storage → tulis `pages`/`regions` → status `published`.
6. Chapter muncul di web. Kegagalan per chapter tidak menghentikan chapter lain; status dan error terlihat di web.

Syarat: PC pemilik menyala selama proses (untuk collector dan orchestrator). Proses di PC ringan karena tidak ada model AI lokal.

## 6. Detail engine per tahap

### 6.1 Collector (`collector/core.py`)
- Playwright dengan **persistent profile** (`BROWSER_PROFILE_DIR`; channel/executable bisa diatur lewat `BROWSER_CHANNEL`/`BROWSER_EXECUTABLE`). Cookie Cloudflare tersimpan; jika ada tantangan, pemilik cukup membuka browser sekali (`show_browser=True`).
- `parse_chapter_url(url)` menebak `series` dan `chapter` dari URL (pola `/title|manga|manhwa|.../<slug>/...chapter-N`). Jika gagal, keduanya bisa diisi manual.
- Banyak situs reader men-scroll **kontainer**, bukan window. `_SCROLL_COLLECT_JS` memilih elemen dengan overflow scroll terbesar dan mencatat semua `<img>` di setiap langkah scroll (lazy-load).
- Penyaringan: `SITE_RULES` per domain (mis. comix.to hanya URL berisi `/hi/`), `URL_BLOCKLIST` (banner, logo, ads, ...), `MIN_SIZE` 400 px.
- Unduh lewat `ctx.request.get` dengan header Referer; cadangannya `fetch` di dalam halaman.
- Keluaran: `raw/NNN.webp` + `manifest.json`, status `collected`.
- `collect_chapters(urls)` sudah mendukung banyak link sekaligus.
- Situs yang sudah teruji: **comix.to** (61 halaman ch15). toonz.to terhalang Cloudflare; ch16 diimpor dari zip unduhan manual.
- **Rencana:** ubah `SITE_RULES` menjadi **adapter per situs** (`match(url)`, `parse(url)`, `find_images(page)`, aturan unduh) + adapter generik sebagai cadangan + impor zip/folder sebagai jalan terakhir. Kasus khusus yang perlu adapter: gambar di `<canvas>`, gambar teracak (scrambled tiles), halaman per gambar (tombol next), proteksi hotlink.

### 6.2 Stage 1 — deteksi + hapus teks (`colab/stage1.py`, berjalan di Kaggle)
- Detektor **ogkalu/comic-text-and-bubble-detector** (RT-DETR v2, Apache-2.0). Kelas: `bubble`, `text_bubble`, `text_free`.
- Halaman webtoon yang tinggi dipotong per tile (tinggi = lebar × 1,5, langkah 75%), lalu kotak digabung dengan NMS.
- Inpainting **LaMa big-lama** (TorchScript) per kotak teks, crop dengan margin, padding ke kelipatan 8.
- Keluaran: `clean/*.webp` + `det.json`.
- Orkestrasi (`collector/kaggle_job.py`): dataset privat `fch404/personal-translator-queue` (file datar `<series>__<folder>__<file>`), kernel script privat `fch404/personal-translator-run` (GPU T4, internet on). Unggah di thread latar; status di `collector/.kaggle-job.json`, log di `collector/.kaggle-job.log`.
- Catatan: jangan membuka mode Edit kernel di web Kaggle saat run berjalan (run akan dibatalkan).

### 6.3 Stage 2 — baca, golongkan, terjemahkan (`collector/glm_stage.py`)
- Model: **GLM 5.3 Flash** (`glm-5-3-flash`) lewat **Neon AI Gateway** (OpenAI-compatible: `{NEON_AI_GATEWAY_BASE_URL}/v1/chat/completions`). Harga $0,15 input / $0,50 output per 1 juta token. Penyedia lain yang didukung: `openrouter`, `zai` (`PROVIDERS` di kode, dipilih lewat `collector/config.json` atau env `PT_GLM_MODEL`).
- **Tanpa OCR terpisah:** GLM melihat langsung potongan gambar setiap area teks.
- `page_regions` memasangkan teks dengan balonnya (flag `shared` jika satu balon berisi beberapa teks).
- Satu permintaan memuat maksimal 20 area / 8 halaman agar model paham konteks adegan. Ringkasan hasil sebelumnya ikut dikirim sebagai konteks.
- 10 kategori: `speech, thought, narration, title, sign, sidenote, sfx_small, sfx_large, credit, other`. Default yang diterjemahkan: `speech, thought, narration, title, sign, sidenote`. SFX dan watermark dibiarkan asli.
- **Glosarium per seri** (`<series>/glossary.json`): nama tokoh, gaya sapaan (aku/kamu), istilah, sinopsis.
- Mode berpikir (reasoning) dimatikan hanya untuk `openrouter` dan `zai`. **Lewat Neon, reasoning menyala** (hasil 9/10 dibuat dalam kondisi ini) dan token berpikir ikut memakai `max_tokens = 2000 + 250 × jumlah area`; engine menggandakan batas itu otomatis bila jawaban terpotong (`finish_reason=length`).
- Cache `glm_cache.json` mencegah pembayaran ganda saat diulang.
- Penanganan error: HTTP 400–404 / API key salah → `glm_blocked` (tidak diulang otomatis). Error lain → `glm_paused`, dilanjutkan otomatis ≥2 menit kemudian. Kuota habis → lanjut setelah pergantian hari UTC.

### 6.4 Koreksi seluruh chapter (`polish`)
- GLM membaca semua terjemahan satu chapter (potongan 120 item) seperti editor: memperbaiki salah ketik, kata janggal, dan nada yang tidak konsisten.
- Hanya baris yang berubah dikembalikan. Versi lama disimpan di `tr_before_polish`, ditandai `polished`.
- Aturan bahasa: kata baku atau kata gaul yang umum dipakai (mis. "nabrak"), bukan bentuk janggal.

### 6.5 Render (`render_page`, `layout_rects`)
- Piksel bersih dari LaMa ditempel hanya di area yang diterjemahkan.
- Teks ditata di dalam balon, ukuran font menyesuaikan, dengan pengaman agar balon berdempetan tidak tabrakan (`_shrink_away`).
- Font: ComicNeue-Bold (dialog), Bangers (SFX). Bisa diganti lewat `font_dialog`/`font_sfx` di config. Font standar sudah disetujui pemilik.
- Keluaran: `id/*.webp`, `translations.json`, PDF (sementara).

## 7. Struktur repo saat ini

```
personal-translator/            (git, branch: development)
├─ engine/                      paket Python `pt` (venv: engine/.venv)
│  ├─ pt/cli.py, actions.py     CLI `pt` + aksi bersama CLI/MCP
│  ├─ pt/mcp_server.py          server MCP `personal-translator` (FastMCP, mcp>=1.2,<2)
│  ├─ pt/worker.py, jobs.py     worker antrean + job di Neon Postgres
│  ├─ pt/collect/               Playwright + adapter per situs
│  ├─ pt/detect/                Stage 1: stage1.py, batch GPU, kernel_runner, backend kaggle/colab
│  ├─ pt/translate/             Stage 2: prompts (dibekukan), llm, glm, render
│  ├─ pt/pipeline/              intake, collect, translate, publish per chapter
│  └─ tests/                    unit, integrasi (skema DB sementara), regresi ch-15/16
├─ db/migrations/               skema SQL bernomor
├─ config/engine.json           {"provider": "neon", "glm_model": "glm-5-3-flash", "gpu_backend": "kaggle"}
├─ colab/translate.ipynb        cadangan manual Stage 1
├─ legacy/                      kode lama (collector, pipeline v1–v3) untuk tes regresi
├─ docs/worker-design.md, spikes/, setup.ps1, README.md
└─ .env                         (tidak di-commit)
```

Tool MCP: `add_chapters`, `import_chapter`, `status`, `retry`, `verify_site`, `library`, `glossary_get`,
`glossary_set`, `worker_control`.

Data: Neon Postgres (`series`, `chapters`, `pages`, `regions`, `jobs`, `gpu_batches`, `usage`, …) + Neon Object
Storage `storage-private` (`{owner}/{seri}/{nomor}/{raw|clean|out}/NNN.webp`). Data lokal PC (profil browser,
font, cache, log) di `%LOCALAPPDATA%\personal-translator`. Google Drive tidak lagi dipakai engine.

## 8. Rancangan data (target)

Semua tabel punya `owner_id` sejak awal (siap multi-pengguna/SaaS).

- `users` — id, email, nama, created_at.
- `series` — id, owner_id, slug, title, source_lang, target_lang, cover_key, glossary (jsonb), created_at.
- `chapters` — id, series_id, owner_id, number (numeric), title, source_url, source_site, status, page_count, error, created_at, updated_at.
- `pages` — id, chapter_id, idx, width, height, raw_key, clean_key, out_key.
- `regions` — id, page_id, bbox, category, source_text, translated_text, translated_before_polish, polished (bool). Dipakai untuk toggle EN/ID dan editor koreksi manual di masa depan.
- `jobs` — id, owner_id, chapter_id, kind (`collect | detect | translate | publish`), status, attempts, payload (jsonb), error, run_after, started_at, finished_at.
- `usage` — id, owner_id, job_id, provider, model, input_tokens, output_tokens, gpu_seconds, cost_usd, created_at.
- `reading_progress` — owner_id, chapter_id, page_idx, updated_at.

Status chapter: `queued → collecting → collected → detecting → detected → translating → translated → publishing → published`, plus `failed`, `paused`, `blocked`.

Kunci Object Storage: `{owner_id}/{series_slug}/{chapter_number}/{raw|clean|id}/{NNN}.webp`. Web mengambil gambar lewat URL bertanda tangan (presigned) atau route proxy, bukan bucket publik.

## 9. Konfigurasi dan secret

Semua secret ada di `.env` (sudah di `.gitignore`). **Jangan pernah mencetak, menempel, atau meng-commit nilainya.** Rujuk nama variabelnya saja:

`KAGGLE_API` (token berawalan `KGAT_`, dipetakan ke `KAGGLE_API_TOKEN`), `HUGGINGFACE_API`, `OPENROUTER_API`, `NEON_AI_GATEWAY_BASE_URL`, `NEON_AI_GATEWAY_TOKEN`, `DATABASE_URL`, `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`.

Env lain: `LIBRARY_DIR`, `BROWSER_PROFILE_DIR`, `BROWSER_CHANNEL`, `BROWSER_EXECUTABLE`, `PT_GLM_MODEL`.

## 10. Aturan yang tidak boleh dilanggar

1. **Terjemahan tidak boleh memakai Claude** (atau asisten coding yang sedang membantu). Terjemahan memakai model khusus di pipeline (saat ini GLM 5.3 Flash via Neon).
2. **Jangan memakai model/layanan berbayar baru tanpa izin eksplisit pemilik.** Kredit Neon AI Gateway boleh dipakai.
3. **Jangan menjalankan model AI di PC pemilik** kecuali pemilik memintanya. Stage 1 di Kaggle/Colab.
4. Secret hanya di `.env`; tidak pernah dicetak, di-log, atau di-commit. Samarkan token di pesan error.
5. Library, storage, dan web pembaca **privat** (konten scan, risiko hak cipta). Jika kelak jadi SaaS publik, pengguna mengunggah atau menautkan komiknya sendiri; platform tidak menyediakan katalog scan.
6. Jangan menurunkan kualitas yang sudah 9/10: perubahan pada prompt, batch, glosarium, atau polish harus diuji ulang pada chapter yang sama dan dibandingkan.
7. Commit hanya bila diminta, di branch `development`.

## 11. Roadmap

1. **Engine rapi (prioritas):** satukan collector, Kaggle, dan GLM menjadi satu paket worker (`pt`) dengan antrean job di Neon Postgres; batch banyak chapter per run Kaggle; adapter per situs; hasil langsung ke Neon Object Storage + DB (Google Drive tidak lagi dipakai).
2. **Web pembaca Next.js:** login (satu pengguna dulu), rak seri, daftar chapter, reader vertikal mobile-first, toggle EN/ID, progres baca, form "tempel link" + status job.
3. **Kualitas lanjutan:** glosarium otomatis (nama/istilah baru dari tiap chapter ditambahkan ke glosarium seri), konteks antar chapter, editor koreksi balon manual di web.
4. **SaaS / open source (belakangan):** API publik untuk engine, multi-tenant penuh, kuota dan pencatatan biaya per pengguna, penyedia GPU bisa diganti (Kaggle → server GPU sendiri/penyedia serverless), lisensi model dicek (RT-DETR Apache-2.0; periksa lisensi LaMa dan font).

## 12. Lingkungan pengembangan

- PC pemilik: Windows, PowerShell, Python venv di `.venv`, Playwright. GPU Intel Arc B580 (tidak dipakai untuk model).
- Server MCP lokal `personal-translator` dipasang di Claude desktop; tool baru butuh restart Claude desktop.
- Kaggle akun `fch404`, GPU T4 gratis dengan kuota mingguan.
- Neon: Postgres + Object Storage + AI Gateway dalam satu proyek.
- Bahasa pemilik: Indonesia. Gaya terjemahan: santai natural (aku/kamu, "nggak", "banget"), sesuai glosarium seri.
