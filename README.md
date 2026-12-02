# personal-translator

Penerjemah komik otomatis (manhwa/manga/manhua bahasa Inggris → bahasa Indonesia) dengan pola
**"terjemahkan dulu, baca belakangan"**: tempel link chapter → tunggu → baca.

Konteks lengkap (tujuan, aturan, roadmap): [PROJECT_BRIEF.md](PROJECT_BRIEF.md).
Rancangan teknis engine: [docs/worker-design.md](docs/worker-design.md).

```
personal-translator/
├── engine/            paket Python `pt`: CLI, worker antrean, server MCP, semua tahap engine
│   ├── pt/collect/    ambil gambar dari situs (Playwright + adapter per situs)
│   ├── pt/detect/     Stage 1 di GPU (Kaggle otomatis / Colab manual): deteksi teks + hapus teks (LaMa)
│   ├── pt/translate/  Stage 2: GLM 5.3 Flash (Neon AI Gateway), koreksi chapter, render teks
│   ├── pt/pipeline/   tahap per chapter: intake, collect, translate, publish
│   └── tests/         unit, integrasi (skema DB sementara), regresi kualitas ch-15/16
├── db/migrations/     skema Neon Postgres (SQL bernomor)
├── config/engine.json pengaturan non-rahasia (model, mode berpikir, backend GPU, font)
├── colab/             notebook cadangan Stage 1 manual
├── legacy/            kode lama (collector/colab v1–v3), hanya referensi tes regresi
└── setup.ps1          setup sekali jalan (Windows)
```

## Alur

```
tempel link ─▶ collect (PC, browser asli) ─▶ detect (GPU Kaggle, banyak chapter sekali jalan)
           ─▶ translate (GLM + koreksi) ─▶ publish (render) ─▶ Neon Object Storage + Postgres ─▶ web (nanti)
```

Status chapter: `queued → collecting → collected → detecting → detected → translating → translated →
publishing → published`, plus `failed`, `paused` (kuota), `blocked` (key/model), `needs_verification`
(situs minta verifikasi anti-bot).

## Setup (sekali)

1. Python 3.11+ dan file `.env` di akar repo berisi (nama saja, nilai jangan dibagikan):
   `DATABASE_URL`, `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`,
   `NEON_AI_GATEWAY_BASE_URL`, `NEON_AI_GATEWAY_TOKEN`, `KAGGLE_API` (token `KGAT_…`).
   Opsional: `PT_OWNER_EMAIL`, `PT_BUCKET` (default `storage-private`), `PT_DATA_DIR`.
2. Dari folder repo:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```
   Membuat `engine\.venv`, memasang Chromium, menerapkan migrasi DB, dan mendaftarkan server MCP
   `personal-translator` ke Claude desktop (config lama dicadangkan ke `.bak`).
   Tambahkan `-Autostart` agar worker otomatis berjalan saat login Windows.
3. Tutup Claude desktop sepenuhnya (termasuk dari system tray), lalu buka lagi.

## Pemakaian

**Lewat Claude** (dari PC atau HP, selama PC menyala): "terjemahkan chapter ini: <link1> <link2> …".
Tool MCP: `add_chapters`, `import_chapter`, `status`, `retry`, `verify_site`, `library`, `glossary_get`,
`glossary_set`, `worker_control`. Worker latar dinyalakan otomatis saat ada pekerjaan.

**Lewat CLI** (`engine\.venv\Scripts\pt.exe`, atau `python -m pt.cli`):

| Perintah | Fungsi |
|---|---|
| `pt add <url…>` | tambah chapter (boleh banyak, beda situs) |
| `pt add --from <folder\|zip> --series S --chapter N [--site toonz.to]` | impor gambar yang diunduh manual |
| `pt worker [--once \| --background \| --stop]` | jalankan antrean |
| `pt status [--all]` | status chapter, antrean, batch GPU, biaya, error terbaru |
| `pt retry <seri>/<nomor> --from translate [--reasoning low --fresh]` | ulangi dari tahap tertentu |
| `pt verify <url>` | buka browser untuk verifikasi anti-bot (diklik sendiri), lalu ulangi chapter situs itu |
| `pt compare <seri>/<nomor> --variants default low --out DIR` | bandingkan varian terjemahan (waktu, token, biaya) |
| `pt fetch <url> --out DIR [--show]` | uji ambil gambar satu chapter tanpa menyentuh DB |
| `pt check [<seri>/<nomor>]` | cek kelengkapan chapter di DB + storage |

## Pengaturan (`config/engine.json`)

| Kunci | Nilai |
|---|---|
| `provider`, `glm_model` | `neon`, `glm-5-3-flash` |
| `reasoning` | kosong = default (hasil 9/10); `medium`; `low` (±3× lebih cepat, ⅓ biaya, sedikit lebih sering keliru) |
| `polish` | `true`/`false` — koreksi seluruh chapter |
| `gpu_backend` | `kaggle` (otomatis) atau `colab` (manual, lihat `colab/translate.ipynb`) |
| `font_dialog`, `font_sfx` | path font kustom (opsional) |

Glosarium per seri (nama tokoh, gaya sapaan, istilah) diatur lewat tool `glossary_set` di Claude.

## Data lokal

`%LOCALAPPDATA%\personal-translator\`: `browser-profile\` (cookie situs), `fonts\`, `work\` (cache, aman
dihapus), `worker.log`, `colab\`. Hasil terjemahan ada di Neon Object Storage (`storage-private`) + Postgres.

## Menambah situs baru

Tambahkan kelas adapter di `engine/pt/collect/adapters.py` (`domains`, `img_must_contain`, atau override
`select_images`/`parse`), lalu uji dengan `pt fetch <url> --out <folder>`. Tanpa adapter khusus, dipakai
heuristik umum (gambar ≥400 px, bukan banner/logo/ikon). Situs yang tidak bisa diambil otomatis: unduh manual
lalu `pt add --from <zip>`.

## Tes

```powershell
engine\.venv\Scripts\python.exe -m pytest engine\tests -q
```

Tes regresi membutuhkan library lama di `G:\My Drive\personal-translator\library` (`PT_LEGACY_LIB`) dan
memastikan permintaan ke GLM serta render identik dengan versi yang dinilai 9/10.
