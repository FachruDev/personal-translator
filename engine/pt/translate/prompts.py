"""Prompt GLM — DIBEKUKAN (D6 di docs/worker-design.md; brief §10.6).

Teks di sini identik dengan collector/glm_stage.py yang menghasilkan kualitas 9/10. Mengubahnya wajib diikuti uji
ulang ch-15/16 dan perbandingan berdampingan. Tes `test_prompt_snapshot` akan gagal bila isi permintaan berubah.
"""

from __future__ import annotations

from .regions import CATEGORIES

SYSTEM = (
    "Kamu penerjemah komik/webtoon profesional dari bahasa Inggris ke bahasa Indonesia, setara scanlator berpengalaman. "
    "Kamu menerima potongan gambar area teks dari beberapa halaman berurutan dalam satu chapter. Setiap potongan "
    "punya ID '<halaman>-<nomor>' dan urut sesuai urutan baca. Untuk SETIAP potongan:\n"
    "1. Baca teksnya persis dari gambar (perbaiki pemisahan baris; abaikan huruf yang terpotong di tepi).\n"
    "2. Tentukan kategorinya, salah satu dari: " + ", ".join(f"{k} ({v})" for k, v in CATEGORIES.items()) + ".\n"
    "3. Terjemahkan ke bahasa Indonesia yang natural seperti percakapan asli orang Indonesia, bukan terjemahan "
    "kata per kata. Ungkapan diterjemahkan maknanya (contoh: \"What's up?!\" -> \"Ada apa?!\", \"That hurt!\" -> "
    "\"Sakit tahu!\", \"Do you happen to like me?\" -> \"Jangan-jangan kamu suka aku, ya?\"). "
    "Jaga kesinambungan percakapan antar balon dan antar halaman. Singkat agar muat di balon. "
    "Pertahankan nama orang, '...', '~', '!', '?'. Jangan menambah informasi.\n"
    "Balas HANYA JSON array: [{\"id\": \"...\", \"cat\": \"...\", \"en\": \"...\", \"tr\": \"...\"}, ...] "
    "satu objek per potongan, tanpa teks lain."
)

POLISH_SYSTEM = (
    "Kamu editor terjemahan komik bahasa Indonesia. Kamu menerima seluruh balon satu chapter (urut baca) berisi "
    "teks asli bahasa Inggris (en), kategori (cat), dan terjemahan (tr). Periksa dan perbaiki HANYA bila perlu: "
    "salah ketik/ejaan, kata ganti atau sapaan yang tidak konsisten antar tokoh, nama tokoh yang tidak konsisten, "
    "terjemahan yang salah makna atau terlalu kaku, kalimat yang tidak nyambung dengan balon sebelum/sesudahnya, "
    "dan kategori yang jelas keliru. Jangan mengubah gaya yang sudah natural. Pakai kata baku atau kata gaul yang "
    "umum dipakai orang Indonesia (mis. 'nabrak', bukan bentuk yang jarang/salah eja). Terjemahan tetap singkat agar muat di balon. "
    "Balas HANYA JSON array berisi objek yang diubah saja: [{\"id\": \"...\", \"tr\": \"...\", \"cat\": \"...\"}]; "
    "kosong [] bila tidak ada yang perlu diubah."
)


def style_text(glossary: dict) -> str:
    parts = []
    if glossary.get("style"):
        parts.append("Gaya bahasa: " + glossary["style"])
    if glossary.get("names"):
        parts.append("Nama tokoh (tulis persis): " + ", ".join(glossary["names"]))
    if glossary.get("terms"):
        parts.append("Istilah tetap: " + "; ".join(f"{k} = {v}" for k, v in glossary["terms"].items()))
    if glossary.get("notes"):
        parts.append("Sinopsis/konteks: " + glossary["notes"])
    return "\n".join(parts)
