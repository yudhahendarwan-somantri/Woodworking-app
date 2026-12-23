"""Alur versi desain: hitung, simpan, setujui. Satu versi = satu transaksi."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import __version__, db
from .engine import costing, templates, validation
from .engine.costing import OtherCosts, Price, PriceBasis
from .engine.cutting import CuttingError
from .engine.model import Design, DesignError, Material, Status

PARAMS = TypeAdapter(templates.FurnitureParams)


ROLE_TEXT = {"carcass": "badan", "back": "panel belakang", "front": "pintu dan muka laci", "drawer": "kotak laci",
             "wpc": "bilah WPC"}


class RuleError(Exception):
    """Permintaan sah bentuknya, tetapi melanggar aturan alur kerja."""


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kerf: float = Field(3, ge=0, le=10)
    trim: float = Field(10, ge=0, le=100)
    strategy: str = "auto"
    labor: int = Field(0, ge=0)
    transport: int = Field(0, ge=0)
    cutting_service: int = Field(0, ge=0)
    installation: int = Field(0, ge=0)
    contingency_percent: Decimal = Field(Decimal(0), ge=0, le=100)

    def other_costs(self) -> OtherCosts:
        return OtherCosts(*(Decimal(v) for v in (self.labor, self.transport, self.cutting_service,
                                                self.installation, self.contingency_percent)))


@dataclass
class Result:
    """Semua keluaran satu versi, dari satu sumber: params + material + harga + pengaturan."""
    design: Design
    checks: list[validation.Check]
    plan: costing.CuttingPlan
    bom: list[costing.BomLine]
    cost: costing.CostReport


def calculate(params, materials: dict[str, Material], settings: Settings, prices: dict[str, Price]) -> Result:
    design = templates.build(params, materials)
    checks = validation.validate(design, settings.trim)
    fits = checks[0]
    if fits.status is Status.FAIL:
        raise DesignError(fits.message)
    plan = costing.cutting_plan(design, settings.kerf, settings.trim, settings.strategy)
    bom = costing.bill_of_materials(design, plan)
    return Result(design, checks, plan, bom, costing.cost_report(bom, prices, settings.other_costs()))


def material_from_row(r: db.MaterialRow) -> Material:
    return Material(r.id, r.name, r.category, r.nominal_thickness, r.measured_thickness, r.form, r.stock_length,
                    r.stock_width, r.cover_width, r.has_grain, r.e_modulus, r.density, r.properties_verified)


def latest_prices(s: Session) -> dict[str, Price]:
    rows = s.scalars(select(db.PriceRow).order_by(db.PriceRow.day, db.PriceRow.created_at))
    return {r.item_key: Price(Decimal(r.amount), r.source, r.day, PriceBasis(r.basis), r.pack_size) for r in rows}


def _inputs(s: Session, params: dict, roles: dict[str, str]):
    p = PARAMS.validate_python(params)
    materials = {}
    for role in templates.required_roles(p):
        row = s.get(db.MaterialRow, roles[role]) if role in roles else None
        if row is None:
            raise DesignError(f"Material untuk {ROLE_TEXT[role]} belum dipilih atau tidak ditemukan")
        materials[role] = material_from_row(row)
    return p, materials


def preview(s: Session, params: dict, roles: dict[str, str], trim: float) -> tuple[Design, list[validation.Check]]:
    """Geometri dan pemeriksaan tanpa optimasi potong, cukup ringan untuk dipanggil setiap kali angka berubah."""
    design = templates.build(*_inputs(s, params, roles))
    return design, validation.validate(design, trim)


def reprice(s: Session, v: db.VersionRow) -> db.VersionRow:
    """Terapkan harga terbaru ke versi yang belum disetujui. Jumlah barang tidak berubah."""
    if v.status == "PRODUCTION_READY":
        raise RuleError(f"R{v.number} sudah disetujui, harganya terkunci. Buat versi baru.")
    prices = latest_prices(s)
    for b in v.bom:
        p = prices.get(b.item_key)
        b.buy_quantity = costing.packs(Decimal(b.quantity), p)
        b.price = _price_json(p)
        b.total = int(costing.rupiah(p.amount * b.buy_quantity)) if p else None
    s.flush()
    return v


def _price_json(p: Price | None) -> dict | None:
    return p and {"amount": int(p.amount), "source": p.source, "day": p.day.isoformat(), "basis": p.basis,
                  "pack_size": p.pack_size}


def cost_summary(v: db.VersionRow) -> dict:
    """Total dari baris tersimpan, memakai rumus yang sama dengan RAB."""
    o = Settings(**v.settings).other_costs()
    goods = Decimal(sum(b.total or 0 for b in v.bom))
    contingency, total = costing.totals(goods, o)
    return {"goods": int(goods), "contingency": int(contingency), "total": int(total),
            "missing": [b.item_key for b in v.bom if b.total is None]}


def create_version(s: Session, project: db.ProjectRow, params: dict, roles: dict[str, str], settings: Settings,
                   note: str = "") -> db.VersionRow:
    p, materials = _inputs(s, params, roles)
    r = calculate(p, materials, settings, latest_prices(s))

    failed = any(c.status is Status.FAIL for c in r.checks)
    number = (s.scalar(select(func.max(db.VersionRow.number)).where(db.VersionRow.project_id == project.id)) or 0) + 1
    v = db.VersionRow(project_id=project.id, number=number, status="CONCEPT" if failed else "VALIDATED",
                      engine_version=__version__, note=note, params=p.model_dump(mode="json"),
                      materials={k: asdict(m) for k, m in materials.items()},
                      settings=settings.model_dump(mode="json"))
    s.add(v)
    s.flush()
    _store(s, v, r)
    s.flush()
    return v


def export_sheet(no: int, placements, cuts, offcuts) -> dict:
    """Bentuk JSON satu lembar, dipakai oleh database dan API."""
    return {"sheet_no": no, "placements": [asdict(p) for p in placements], "cuts": [asdict(c) for c in cuts],
            "offcuts": [list(o) for o in offcuts]}


def material_names(v: db.VersionRow) -> dict[str, str]:
    return {m["key"]: m["name"] for m in v.materials.values()}


def _store(s: Session, v: db.VersionRow, r: Result) -> None:
    ids = {}
    for c in r.design.components:
        row = db.ComponentRow(id=db._id(), version_id=v.id, code=c.code, name=c.name, role=c.role, group=c.group,
                              material_key=c.material.key, quantity=c.quantity, length=c.length, width=c.width,
                              thickness=c.thickness, cut_length=c.cut_length, cut_width=c.cut_width,
                              grain_locked=c.grain_locked, boxes=[asdict(b) for b in c.boxes],
                              banding=asdict(c.banding) | {"thickness": c.banding_thickness})
        ids[c.code] = row.id
        s.add(row)
    s.flush()
    for i, c in enumerate(r.checks):
        s.add(db.CheckRow(version_id=v.id, position=i, name=c.name, status=c.status, basis=c.basis, message=c.message))
    for i, ln in enumerate(r.cost.lines):
        b, p = ln.bom, ln.price
        s.add(db.BomRow(version_id=v.id, position=i, item_key=b.key, category=b.category, name=b.name,
                        quantity=str(b.quantity), unit=b.unit, basis=b.basis, sources=list(b.sources),
                        buy_quantity=ln.buy_quantity, total=int(ln.total) if ln.total is not None else None,
                        price=_price_json(p)))

    def pattern(job, no, *sheet):
        d = export_sheet(no, *sheet)
        places = d.pop("placements")
        pat = db.PatternRow(id=db._id(), version_id=v.id, job_id=job.id, **d)
        s.add(pat)
        s.flush()
        for n, p in enumerate(places):
            s.add(db.PlacementRow(version_id=v.id, pattern_id=pat.id, component_id=ids[p.pop("code")], position=n, **p))

    for i, (key, ly) in enumerate(r.plan.sheets.items()):
        job = db.CuttingJobRow(id=db._id(), version_id=v.id, position=i, material_key=key, form="sheet",
                               kerf=r.plan.kerf, trim=r.plan.trim, strategy=ly.strategy, quality=ly.quality,
                               lower_bound=ly.lower_bound, utilization=ly.utilization, scrap_percent=ly.scrap_percent)
        s.add(job)
        s.flush()
        for no, sh in enumerate(ly.sheets, 1):
            pattern(job, no, sh.placements, sh.cuts, sh.offcuts)
    widths = {c.code: c.cut_width for c in r.design.components}
    for i, (key, bl) in enumerate(r.plan.bars.items(), len(r.plan.sheets)):
        job = db.CuttingJobRow(id=db._id(), version_id=v.id, position=i, material_key=key, form="strip",
                               kerf=bl.kerf, trim=0, strategy="best-fit-decreasing", quality=bl.quality,
                               lower_bound=bl.lower_bound)
        s.add(job)
        s.flush()
        for no, bar in enumerate(bl.bars, 1):
            pattern(job, no, *bl.as_sheet(bar, widths))


def replay(v: db.VersionRow) -> Result:
    """Hitung ulang dari salinan yang tersimpan dan pastikan hasilnya sama dengan isi database."""
    materials = {k: Material(**m) for k, m in v.materials.items()}
    prices = {b.item_key: Price(Decimal(b.price["amount"]), b.price["source"], date.fromisoformat(b.price["day"]),
                                PriceBasis(b.price["basis"]), b.price["pack_size"]) for b in v.bom if b.price}
    r = calculate(PARAMS.validate_python(v.params), materials, Settings(**v.settings), prices)
    now = [(c.code, c.quantity, c.cut_length, c.cut_width) for c in r.design.components]
    if now != [(c.code, c.quantity, c.cut_length, c.cut_width) for c in v.components]:
        raise RuleError(f"R{v.number} dibuat dengan mesin versi {v.engine_version} dan tidak bisa dihitung ulang "
                        "dengan hasil yang sama. Buat versi baru.")
    stored = [[(p.x, p.y) for p in pat.placements] for j in v.cutting if j.form == "sheet" for pat in j.patterns]
    if stored != [[(p.x, p.y) for p in sh.placements] for ly in r.plan.sheets.values() for sh in ly.sheets]:
        raise RuleError(f"Pola potong R{v.number} berbeda dari yang tersimpan. Buat versi baru.")
    return r


def open_issues(v: db.VersionRow) -> list[str]:
    return [c.name for c in v.checks if c.status in (Status.WARNING, Status.NOT_VERIFIED)]


def approve(s: Session, v: db.VersionRow, acknowledged: list[str]) -> db.VersionRow:
    from .documents import pdf, workbook
    if v.status == "PRODUCTION_READY":
        raise RuleError(f"R{v.number} sudah disetujui")
    failed = [c.name for c in v.checks if c.status == Status.FAIL]
    if failed:
        raise RuleError("Belum bisa disetujui, pemeriksaan gagal: " + ", ".join(failed))
    pending = [n for n in open_issues(v) if n not in acknowledged]
    if pending:
        raise RuleError("Peringatan belum ditinjau: " + ", ".join(pending))
    result = replay(v)
    title = f"{v.project.name} · R{v.number}"
    stem = f"{''.join(ch if ch.isalnum() else '-' for ch in v.project.name.lower()).strip('-')}-R{v.number}"
    ready = "Siap produksi"
    for kind, data in (("pdf", pdf.render(result, title, v.project_id, ready)),
                       ("xlsx", workbook.render(result, title, v.project_id, ready))):
        s.add(db.DocumentRow(version_id=v.id, kind=kind, filename=f"{stem}.{kind}", content=data,
                             sha256=hashlib.sha256(data).hexdigest()))
    s.flush()
    v.status, v.approved_at, v.acknowledged = "PRODUCTION_READY", db._now(), acknowledged
    s.flush()
    return v


def compare(a: db.VersionRow, b: db.VersionRow) -> dict:
    """Dampak revisi: apa yang harus dipotong, dibeli, atau dibaca ulang."""
    def parts(v):
        # Dicocokkan lewat nama: kode bergeser bila ada komponen yang ditambah atau dihapus.
        return {c.name: {"code": c.code, "quantity": c.quantity, "cut_length": c.cut_length, "cut_width": c.cut_width,
                         "thickness": c.thickness} for c in v.components}

    def items(v):
        return {i.item_key: {"name": i.name, "quantity": i.quantity, "unit": i.unit} for i in v.bom}

    def diff(x, y):
        return {k: {"before": x.get(k), "after": y.get(k)} for k in sorted(x.keys() | y.keys()) if x.get(k) != y.get(k)}
    flat_a, flat_b = a.params, b.params
    components = diff(parts(a), parts(b))
    return {"params": diff(flat_a, flat_b), "components": components, "bom": diff(items(a), items(b)),
            "assembly_affected": bool(components)}


__all__ = ["CuttingError", "DesignError", "RuleError", "Settings", "approve", "compare", "create_version", "replay"]
