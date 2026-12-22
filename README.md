# Woodcraft Studio

Aplikasi perencanaan woodworking untuk pemakaian pribadi di laptop: parameter furnitur masuk, lalu keluar ukuran
komponen, pemeriksaan teknik, BOM, pola potong, dan paket PDF/Excel. Data disimpan di satu file SQLite.

Status: mesin hitung, API, dan dokumen sudah ada. Antarmuka web belum.

## Menjalankan

```
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/woodcraft        # http://127.0.0.1:8321/docs
.venv/bin/python -m pytest
```

Data ada di `~/WoodcraftStudio/woodcraft.db`; ganti lokasinya lewat variabel `WOODCRAFT_DB`. Untuk mencadangkan,
tutup aplikasi lalu salin file itu.

Server tidak punya login dan hanya mendengarkan di 127.0.0.1. Jangan membukanya ke jaringan sebelum ada login.

## Susunan

| Folder | Isi |
| --- | --- |
| `woodcraft/engine` | Hitungan murni: template, validasi, cutting, BOM, biaya. Tidak mengenal database atau AI. |
| `woodcraft/service.py` | Versi desain, persetujuan, perbandingan revisi. |
| `woodcraft/api.py`, `db.py`, `migrations` | API HTTP dan skema data. |
| `woodcraft/documents` | PDF dan Excel. |

## Aturan yang dijaga tes

- Geometri memakai tebal terukur bila ada, dibulatkan ke 0,1 mm.
- Setiap pola potong diperiksa ulang oleh `cutting.verify`, yang tidak memakai struktur milik optimizer.
- Label "terbukti minimum" hanya muncul bila jumlah lembar sama dengan batas bawah atau dibuktikan oleh solver.
- Versi yang disetujui dikunci oleh trigger database, termasuk PDF dan Excel-nya.
- Harga yang kosong dilaporkan kosong, tidak ditebak.
