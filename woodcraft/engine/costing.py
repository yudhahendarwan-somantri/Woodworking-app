"""BOM dan RAB. Uang selalu Decimal rupiah bulat; harga yang tidak ada tetap kosong, tidak pernah ditebak."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from .cutting import BarLayout, Layout, Part, Quality, Stock, optimize, optimize_bars, prove_minimum
from .model import Basis, Design


def rupiah(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1), rounding=ROUND_HALF_UP)


class PriceBasis(StrEnum):
    VERIFIED = "verified"    # dari nota atau penawaran
    ESTIMATED = "estimated"  # perkiraan pengguna


@dataclass(frozen=True)
class Price:
    amount: Decimal
    source: str
    day: date
    basis: PriceBasis
    #: Isi per satuan beli, misalnya 100 untuk satu dus sekrup isi 100.
    pack_size: int = 1


@dataclass(frozen=True)
class BomLine:
    key: str
    category: str
    name: str
    quantity: Decimal
    unit: str
    sources: tuple[str, ...]
    basis: Basis
    #: Hasil dari cutting plan sudah memuat sisa potongan, sehingga tidak boleh ditambah waste lagi.
    waste_included: bool = False


@dataclass(frozen=True)
class CostLine:
    bom: BomLine
    buy_quantity: int
    price: Price | None
    total: Decimal | None


@dataclass(frozen=True)
class OtherCosts:
    labor: Decimal = Decimal(0)
    transport: Decimal = Decimal(0)
    cutting_service: Decimal = Decimal(0)
    installation: Decimal = Decimal(0)
    contingency_percent: Decimal = Decimal(0)


@dataclass(frozen=True)
class CostReport:
    lines: list[CostLine]
    other: OtherCosts
    goods: Decimal
    contingency: Decimal
    total: Decimal
    missing: list[str]

    @property
    def complete(self) -> bool:
        return not self.missing


@dataclass
class CuttingPlan:
    kerf: float
    trim: float
    sheets: dict[str, Layout]
    bars: dict[str, BarLayout]
    parts: dict[str, list[Part]]


def cutting_plan(design: Design, kerf: float = 3, trim: float = 10, strategy: str = "auto",
                 prove_seconds: float = 10) -> CuttingPlan:
    groups = defaultdict(list)
    for c in design.components:
        groups[c.material.key].append(c)
    plan = CuttingPlan(kerf, trim, {}, {}, {})
    for key, comps in groups.items():
        m = comps[0].material
        if m.form == "strip":
            plan.bars[key] = optimize_bars([(c.code, c.cut_length, c.quantity) for c in comps], m.stock_length, kerf)
            continue
        parts = [Part(c.code, c.cut_length, c.cut_width, c.quantity, not c.grain_locked) for c in comps]
        plan.parts[key] = parts
        layout = optimize(parts, Stock(m.stock_length, m.stock_width, kerf, trim), strategy)
        if layout.quality is not Quality.OPTIMAL and prove_seconds and prove_minimum(
                parts, layout.stock, len(layout.sheets), prove_seconds):
            layout.quality = Quality.OPTIMAL
        plan.sheets[key] = layout
    return plan


#: Tambahan edge banding untuk pemangkasan ujung.
BANDING_ALLOWANCE = Decimal("1.10")


def bill_of_materials(design: Design, plan: CuttingPlan) -> list[BomLine]:
    lines = []
    by_mat = defaultdict(list)
    for c in design.components:
        by_mat[c.material.key].append(c)
    for key, comps in by_mat.items():
        m = comps[0].material
        count, unit = ((len(plan.bars[key].bars), "batang") if key in plan.bars
                       else (len(plan.sheets[key].sheets), "lembar"))
        lines.append(BomLine(f"material:{key}", "Material", m.name, Decimal(count), unit,
                             tuple(c.code for c in comps), Basis.CALCULATED, waste_included=True))
    banding = defaultdict(list)
    for c in design.components:
        if c.banding_mm:
            banding[(c.material.key, c.material.name, c.thickness, c.banding_thickness)].append(c)
    for (key, name, t, bt), comps in banding.items():
        metres = Decimal(str(sum(c.banding_mm for c in comps))) / 1000 * BANDING_ALLOWANCE
        lines.append(BomLine(f"banding:{key}:{bt:g}", "Edge banding",
                             f"Edge banding {bt:g} mm untuk {name} (tebal {t:g} mm)".replace(".", ","),
                             metres.quantize(Decimal("0.1")), "m", tuple(c.code for c in comps),
                             Basis.CALCULATED, waste_included=True))
    hw = defaultdict(list)
    for h in design.hardware:
        hw[(h.key, h.name, h.unit)].append(h)
    for (key, name, unit), hs in hw.items():
        lines.append(BomLine(f"hardware:{key}", "Hardware", name, Decimal(sum(h.quantity for h in hs)), unit,
                             tuple(dict.fromkeys(h.source for h in hs)), Basis.ESTIMATED))
    area = sum(2 * c.length * c.width * c.quantity for c in design.components if c.material.form == "sheet")
    lines.append(BomLine("finishing:surface", "Finishing", "Luas permukaan yang difinishing (dua muka)",
                         Decimal(str(round(area / 1e6, 2))), "m²",
                         tuple(c.code for c in design.components if c.material.form == "sheet"), Basis.CALCULATED))
    return lines


def packs(quantity: Decimal, price: Price | None) -> int:
    return math.ceil(quantity / (price.pack_size if price else 1))


def totals(goods: Decimal, other: OtherCosts) -> tuple[Decimal, Decimal]:
    """(cadangan, total)."""
    base = goods + other.labor + other.transport + other.cutting_service + other.installation
    contingency = rupiah(base * other.contingency_percent / 100)
    return contingency, rupiah(base + contingency)


def cost_report(bom: list[BomLine], prices: dict[str, Price], other: OtherCosts | None = None) -> CostReport:
    other = other or OtherCosts()
    lines, missing, goods = [], [], Decimal(0)
    for b in bom:
        p = prices.get(b.key)
        count = packs(b.quantity, p)
        total = rupiah(p.amount * count) if p else None
        if p is None:
            missing.append(b.key)
        else:
            goods += total
        lines.append(CostLine(b, count, p, total))
    contingency, total = totals(goods, other)
    return CostReport(lines, other, goods, contingency, total, missing)
