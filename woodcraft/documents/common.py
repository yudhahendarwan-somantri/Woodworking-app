"""Isi dokumen yang dipakai bersama oleh PDF dan Excel."""
from __future__ import annotations

import math

STATUS_TEXT = {"PASS": "Lolos", "WARNING": "Peringatan", "FAIL": "Gagal", "NOT_VERIFIED": "Belum diverifikasi"}
QUALITY_TEXT = {"OPTIMAL": "jumlah lembar terbukti minimum", "BEST_FOUND": "terbaik yang ditemukan",
                "FEASIBLE": "layak, satu strategi"}
WORKFLOW = ["Persiapan proyek", "Belanja material", "Pemeriksaan material dan ukur tebal", "Penandaan lembar",
            "Pemotongan", "Edge banding", "Pengeboran", "Persiapan sambungan", "Perakitan", "Pengamplasan",
            "Finishing", "Pemasangan", "Pemeriksaan akhir"]


def num(v: float) -> str:
    """Koma desimal, tanpa pemisah ribuan: "1.800" di bengkel mudah terbaca sebagai 1,8."""
    return f"{v:.1f}".replace(".", ",").removesuffix(",0")


def rp(v) -> str:
    return "" if v is None else "Rp " + f"{int(v):,}".replace(",", ".")


def edges(c) -> str:
    b = c.banding
    return " ".join(n for n, on in (("L1", b.l1), ("L2", b.l2), ("W1", b.w1), ("W2", b.w2)) if on) or "-"


def qc_items(design) -> list[str]:
    out = ["Ukuran potong setiap komponen sesuai cutting list, toleransi ±0,5 mm"]
    if design.kind == "cabinet":
        back = next(x for x in design.components if x.role == "back")
        h = back.length
        out.append(f"Kedua diagonal belakang badan sama: {num(math.hypot(design.width, h))} mm, selisih maksimal 2 mm")
    out += [f"Ukuran luar {num(design.width)} × {num(design.height)} × {num(design.depth)} mm",
            "Tepi potongan bersih, tidak gompal", "Edge banding rapat dan rata",
            "Kepala sekrup tidak menonjol dan papan tidak pecah"]
    if design.moving_fronts:
        out.append("Pintu dan laci bergerak bebas, celah seragam")
    if design.wall_anchor:
        out.append("Terikat ke dinding dan tidak bergerak saat ditarik dari atas")
    out.append("Permukaan finishing rata dan kering")
    return out
