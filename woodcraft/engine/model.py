"""Tipe data inti. Semua ukuran geometri dalam milimeter, dibulatkan ke 0,1 mm."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


def mm(value: float) -> float:
    """Aturan pembulatan geometri tunggal: 0,1 mm."""
    return round(float(value) + 1e-9, 1)


class Status(StrEnum):
    PASS = "PASS"
    WARNING = "WARNING"
    FAIL = "FAIL"
    NOT_VERIFIED = "NOT_VERIFIED"


class Basis(StrEnum):
    """Asal sebuah angka: dihitung dari masukan, atau bergantung pada asumsi."""
    CALCULATED = "calculated"
    ESTIMATED = "estimated"


class DesignError(ValueError):
    """Parameter tidak menghasilkan furnitur yang mungkin dibuat."""


@dataclass(frozen=True)
class Material:
    key: str
    name: str
    category: str
    nominal_thickness: float
    #: Hasil ukur jangka sorong. None = belum diukur, geometri memakai tebal nominal.
    measured_thickness: float | None = None
    #: "sheet" dipotong 2D; "strip" (WPC, kayu solid) dipotong 1D per batang.
    form: str = "sheet"
    stock_length: float = 2440
    stock_width: float = 1220
    #: Lebar efektif setelah lidah-alur terpasang; hanya untuk strip.
    cover_width: float | None = None
    has_grain: bool = True
    #: Modulus elastisitas (MPa) dan massa jenis (kg/m3). None = tidak diketahui.
    e_modulus: float | None = None
    density: float | None = None
    #: True bila sifat mekanik berasal dari data teknis produk yang dibeli.
    properties_verified: bool = False

    @property
    def thickness(self) -> float:
        return mm(self.measured_thickness if self.measured_thickness else self.nominal_thickness)


@dataclass(frozen=True)
class Box:
    """Kotak sejajar sumbu. x = kiri-kanan, y = depan-belakang, z = lantai-atas."""
    x: float
    y: float
    z: float
    dx: float
    dy: float
    dz: float

    def overlap(self, other: Box) -> tuple[float, float, float]:
        def axis(a, da, b, db):
            return min(a + da, b + db) - max(a, b)
        return (axis(self.x, self.dx, other.x, other.dx),
                axis(self.y, self.dy, other.y, other.dy),
                axis(self.z, self.dz, other.z, other.dz))


@dataclass(frozen=True)
class EdgeBanding:
    """L1/L2 = dua sisi sepanjang `length`; W1/W2 = dua sisi sepanjang `width`."""
    l1: bool = False
    l2: bool = False
    w1: bool = False
    w2: bool = False


@dataclass
class Component:
    code: str
    name: str
    role: str
    material: Material
    #: Ukuran jadi, termasuk edge banding. `length` selalu searah serat bila grain_locked.
    length: float
    width: float
    boxes: list[Box]
    grain_locked: bool = True
    banding: EdgeBanding = field(default_factory=EdgeBanding)
    banding_thickness: float = 0.0
    group: str = "carcass"

    @property
    def quantity(self) -> int:
        return len(self.boxes)

    @property
    def thickness(self) -> float:
        return self.material.thickness

    @property
    def cut_length(self) -> float:
        """Ukuran potong = ukuran jadi dikurangi edge banding di kedua ujung."""
        return mm(self.length - self.banding_thickness * (self.banding.w1 + self.banding.w2))

    @property
    def cut_width(self) -> float:
        return mm(self.width - self.banding_thickness * (self.banding.l1 + self.banding.l2))

    @property
    def banding_mm(self) -> float:
        b = self.banding
        return ((b.l1 + b.l2) * self.length + (b.w1 + b.w2) * self.width) * self.quantity


@dataclass(frozen=True)
class HardwareItem:
    key: str
    name: str
    quantity: int
    unit: str
    #: Kode komponen atau operasi yang membutuhkan item ini.
    source: str
    basis: Basis = Basis.ESTIMATED


@dataclass(frozen=True)
class Span:
    """Panel datar yang memikul beban di antara dua tumpuan."""
    code: str
    span: float
    depth: float
    load_kg_per_m: float
    material: Material
    #: Jumlah momen inersia balok penguat di bawah panel (mm4), tanpa aksi komposit.
    stiffener_inertia: float = 0.0


@dataclass
class Design:
    kind: str
    width: float
    height: float
    depth: float
    components: list[Component]
    hardware: list[HardwareItem]
    spans: list[Span]
    steps: list[str]
    #: Lebar dan tinggi daun pintu, untuk pemeriksaan engsel.
    doors: list[tuple[str, float, float]] = field(default_factory=list)
    moving_fronts: bool = False
    wall_anchor: bool = False
    freestanding: bool = True
    notes: list[str] = field(default_factory=list)
    #: Kegagalan yang hanya diketahui template, misalnya rel laci yang tidak muat.
    template_failures: list[tuple[str, str]] = field(default_factory=list)
