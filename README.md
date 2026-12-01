# personal-translator

Baca komik berbahasa asing dalam bahasa Indonesia: ambil dulu, terjemahkan dulu, baca belakangan.

```
personal-translator/
├── collector/   MCP server + Playwright: ambil gambar chapter dari situs baca
├── colab/       notebook penerjemah (deteksi balon → OCR → terjemah → render)  [berikutnya]
├── reader/      web app PWA untuk baca di HP                                    [berikutnya]
└── setup.ps1    setup sekali jalan untuk collector
```

## Struktur library (di Google Drive)

```
library/
├── library.json                         indeks semua judul & chapter + status
└── <judul>/ch-015/
    ├── manifest.json                    sumber, jumlah halaman, status
    ├── raw/001.webp … 023.webp           gambar asli, urut sesuai urutan baca
    └── id/001.webp …                     hasil terjemahan (diisi Colab)
```

Status chapter: `collected` → `translating` → `translated`.

## Setup collector (sekali)

1. Pasang **Python 3.10+** dan (disarankan) **Google Drive for Desktop** supaya library otomatis tersinkron.
2. Di PowerShell, dari folder ini:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```
   Script mencari `G:\My Drive` otomatis. Kalau lokasinya lain:
   `.\setup.ps1 -LibraryDir "D:\GoogleDrive\personal-translator\library"`
3. Tutup Claude desktop sepenuhnya (juga dari system tray), lalu buka lagi.

## Pemakaian

Di chat Claude (dari PC atau HP, selama Claude desktop di PC terbuka):

> ambil chapter ini: https://comix.to/title/…/5624910-chapter-15

Tool yang tersedia: `collect_chapter`, `collect_chapters`, `list_library`, `library_location`.

Kalau situs meminta verifikasi Cloudflare, Claude akan mengulang dengan `show_browser=True`: jendela browser
muncul, klik verifikasinya sekali, dan cookie-nya tersimpan di `collector/.browser-profile` untuk chapter berikutnya.

Tes manual tanpa Claude:

```powershell
$env:LIBRARY_DIR="G:\My Drive\personal-translator\library"
.\collector\.venv\Scripts\python.exe collector\cli.py "URL_CHAPTER" --show
```

## Menambah situs baru

Kalau gambar yang terambil salah (banner ikut, atau halaman tidak lengkap), tambahkan aturan di
`SITE_RULES` pada `collector/core.py`, misalnya `"situs.com": {"img_must_contain": "/chapters/"}`.
Tanpa aturan, collector memakai heuristik: gambar ≥400 px, bukan banner/logo/ikon.

Opsi lingkungan: `BROWSER_CHANNEL=msedge` (pakai Edge yang sudah terpasang), `BROWSER_EXECUTABLE`, `BROWSER_PROFILE_DIR`.
