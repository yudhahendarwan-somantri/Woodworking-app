"""Lima proyek uji dari blueprint. Material di sini data demonstrasi, bukan produk atau harga nyata."""
from __future__ import annotations

from .model import Material
from .templates import CabinetParams, DeskParams, TvWallParams

# Kekakuan 5.500 MPa sengaja di bawah 7.465 MPa hasil uji kayu lapis meranti
# (Supriadi dkk. 2020, https://core.ac.uk/download/349572092.pdf). Massa jenis belum dipakai dalam hitungan.
_PLY = {"category": "plywood", "e_modulus": 5500}
PLY18 = Material("ply18", "Multipleks 18 mm (demo)", nominal_thickness=18, **_PLY)
PLY15 = Material("ply15", "Multipleks 15 mm (demo)", nominal_thickness=15, **_PLY)
PLY12 = Material("ply12", "Multipleks 12 mm (demo)", nominal_thickness=12, **_PLY)
PLY9 = Material("ply9", "Multipleks 9 mm (demo)", nominal_thickness=9, **_PLY)
PLY6 = Material("ply6", "Multipleks 6 mm (demo)", nominal_thickness=6, **_PLY)
WPC = Material("wpc", "Panel WPC 2900 × 160 × 12 mm (demo)", "wpc", 12, form="strip", stock_length=2900,
               stock_width=160, cover_width=150)

CAB = {"carcass": PLY18, "back": PLY6, "front": PLY15, "drawer": PLY12}


def shelf(n, doors=0):
    return {"kind": "shelves", "shelves": n, "doors": doors}


BENCHMARKS = {
    "lemari-sepatu": ("Lemari sepatu 1200 × 1800 × 350", CabinetParams(
        width=1200, height=1800, depth=350, bays=[shelf(6, 1), shelf(6, 1)], plinth_height=80,
        shelf_load_kg_per_m=15, banding_thickness=1, wall_anchor=True), CAB),
    "rak-buku": ("Rak buku 800 × 1800 × 300", CabinetParams(
        width=800, height=1800, depth=300, bays=[shelf(5), shelf(5)], plinth_height=60,
        shelf_load_kg_per_m=52, banding_thickness=1, wall_anchor=True), CAB),
    "meja-kerja": ("Meja kerja 1200 × 750 × 600", DeskParams(
        template="desk", width=1200, height=750, depth=600, front_rail_height=100, top_load_kg_per_m=60,
        banding_thickness=1), {"carcass": PLY18}),
    "kitchen-cabinet": ("Kitchen cabinet bawah 1800 × 820 × 580", CabinetParams(
        width=1800, height=820, depth=580, plinth_height=100, shelf_load_kg_per_m=30, banding_thickness=1,
        bays=[shelf(1, 1), {"kind": "drawers", "drawers": 3}, shelf(1, 2)], wall_anchor=True), CAB),
    "tv-wall": ("TV wall 2400 × 2400 plywood + WPC", TvWallParams(
        template="tv_wall", width=2400, height=2400, wpc_width=1500, console_height=350, console_depth=350,
        console_bays=4, console_load_kg_per_m=30, banding_thickness=1),
        {"carcass": PLY18, "back": PLY9, "wpc": WPC}),
}
