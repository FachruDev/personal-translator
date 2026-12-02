"""Tahap pipeline per chapter (collect, translate, publish) + penerimaan chapter baru (intake).

Tahap detect berjalan berkelompok di GPU (lihat pt.detect.batch). Setiap tahap idempoten: mengecek hasil yang
sudah ada di storage/DB dan hanya mengerjakan sisanya.
"""
