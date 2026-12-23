# Woodcraft Studio

Aplikasi perencanaan woodworking untuk pemakaian pribadi di laptop: parameter furnitur masuk, lalu keluar ukuran
komponen, pemeriksaan teknik, BOM, pola potong, dan paket PDF/Excel. Data disimpan di satu file SQLite.

## Menjalankan di Mac

Klik dua kali `Woodcraft Studio.command`. Browser terbuka sendiri. Tutup jendela Terminal untuk menghentikannya.
Pemakaian pertama perlu internet: skrip memasang [uv](https://docs.astral.sh/uv/) setelah bertanya, lalu Python dan
pustakanya. Bila macOS menolak membuka berkas itu, izinkan lewat Pengaturan Sistem, Privasi & Keamanan.

Di sistem lain: `uv run woodcraft`, lalu buka http://127.0.0.1:8321.

Data ada di `~/WoodcraftStudio/woodcraft.db`; ganti lokasinya lewat variabel `WOODCRAFT_DB`. Untuk mencadangkan,
tutup aplikasi lalu salin file itu.

## Memperbarui

Tutup aplikasi, ganti folder aplikasinya dengan unduhan terbaru, lalu jalankan seperti biasa. Data tidak ada di folder
aplikasi, jadi tidak ikut terganti. Bila susunan database berubah, salinan `woodcraft-cadangan-<waktu>.db` dibuat di
folder data sebelum database diperbarui.

Server tidak punya login dan hanya mendengarkan di 127.0.0.1. Jangan membukanya ke jaringan sebelum ada login.

## Susunan

| Folder | Isi |
| --- | --- |
| `woodcraft/engine` | Hitungan murni: template, validasi, cutting, BOM, biaya. Tidak mengenal database atau AI. |
| `woodcraft/service.py` | Versi desain, persetujuan, perbandingan revisi. |
| `woodcraft/progress.py` | Pembelian, lembar yang sudah dipotong, tahapan, biaya aktual. |
| `woodcraft/api.py`, `db.py`, `migrations` | API HTTP dan skema data. |
| `woodcraft/documents` | PDF dan Excel. |
| `web` | Sumber tampilan (Next.js, Three.js). Hasil build-nya ada di `woodcraft/static`. |

## Aturan yang dijaga tes

- Geometri memakai tebal terukur bila ada, dibulatkan ke 0,1 mm.
- Setiap pola potong diperiksa ulang oleh `cutting.verify`, yang tidak memakai struktur milik optimizer.
- Label "terbukti minimum" hanya muncul bila jumlah lembar sama dengan batas bawah atau dibuktikan oleh solver.
- Versi yang disetujui dikunci oleh trigger database, termasuk PDF dan Excel-nya.
- Revisi hanya memakai ulang panel yang sudah dipotong bila material, ukuran, dan arah seratnya sama.
- Database dari v0.1.0 (`tests/data`) terbuka dengan isi yang sama setelah migrasi, dan cadangannya dibuat.
- Harga yang kosong dilaporkan kosong, tidak ditebak.

## Mengembangkan

```
uv sync --extra dev && uv run pytest
uv run woodcraft --no-browser      # API di port 8321
cd web && npm ci && npm run dev    # tampilan di port 3000
npm run build                      # wajib setelah mengubah web/, lalu commit woodcraft/static
```

Tes browser memakai Chromium milik Playwright: `uv run playwright install chromium`. Tanpa itu, tesnya dilewati.
