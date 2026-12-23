"""Pelaksanaan proyek: pembelian, pemotongan, tahapan, dan biaya aktual, dibandingkan dengan satu versi desain."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import db
from .documents.common import WORKFLOW
from .engine import costing, cutting
from .engine.cutting import Part, Stock
from .engine.execution import Need, Piece, reuse, still_to_buy
from .service import RuleError, Settings, export_sheet, material_names

EXPENSES = {"labor": "Upah", "transport": "Transportasi", "cutting_service": "Jasa potong",
            "installation": "Pemasangan", "other": "Lain-lain"}
GOODS = ("Material", "Edge banding", "Hardware", "Finishing")

_optimize = lru_cache(maxsize=64)(lambda parts, stock: cutting.optimize(list(parts), stock))


def default_tasks(project_id: str) -> list[db.TaskRow]:
    return [db.TaskRow(project_id=project_id, position=i, name=n) for i, n in enumerate(WORKFLOW)]


def _cuts(s: Session, project_id: str) -> list[tuple[db.CutRow, int]]:
    q = (select(db.CutRow, db.VersionRow.number).join(db.VersionRow, db.CutRow.version_id == db.VersionRow.id)
         .where(db.CutRow.project_id == project_id).order_by(db.CutRow.created_at))
    return [(c, n) for c, n in s.execute(q)]


def _needs(v: db.VersionRow) -> list[Need]:
    return [Need(c.material_key, c.code, c.name, c.cut_length, c.cut_width, c.quantity, c.grain_locked)
            for c in v.components]


def _stored_plan(v: db.VersionRow) -> list[dict]:
    codes = {c.id: c.code for c in v.components}
    return [{"material_key": j.material_key, "form": j.form, "sheets": [
        {"sheet_no": p.sheet_no, "cuts": p.cuts, "offcuts": p.offcuts, "placements": [
            {"code": codes[q.component_id], "x": q.x, "y": q.y, "length": q.length, "width": q.width,
             "rotated": q.rotated} for q in p.placements]} for p in j.patterns]} for j in v.cutting]


def _remaining_plan(v: db.VersionRow, left: dict[str, int]) -> list[dict]:
    """Pola baru hanya untuk panel yang belum ada."""
    settings = Settings(**v.settings)
    materials = {m["key"]: m for m in v.materials.values()}
    groups = defaultdict(list)
    for c in v.components:
        if left[c.code]:
            groups[c.material_key].append(c)
    out = []
    for key, comps in groups.items():
        m = materials[key]
        if m["form"] == "strip":
            bars = cutting.optimize_bars([(c.code, c.cut_length, left[c.code]) for c in comps], m["stock_length"],
                                         settings.kerf)
            widths = {c.code: c.cut_width for c in comps}
            sheets = [export_sheet(no, *bars.as_sheet(bar, widths)) for no, bar in enumerate(bars.bars, 1)]
        else:
            parts = tuple(Part(c.code, c.cut_length, c.cut_width, left[c.code], not c.grain_locked) for c in comps)
            layout = _optimize(parts, Stock(m["stock_length"], m["stock_width"], settings.kerf, settings.trim))
            sheets = [export_sheet(no, sh.placements, sh.cuts, sh.offcuts) for no, sh in enumerate(layout.sheets, 1)]
        out.append({"material_key": key, "form": m["form"], "sheets": sheets})
    return out


def _state(s: Session, v: db.VersionRow):
    cuts = _cuts(s, v.project_id)
    earlier = [Piece(c.material_key, **p) for c, n in cuts if n < v.number for p in c.pieces]
    reused, left, unused = reuse(_needs(v), earlier)
    frozen = s.scalar(select(db.CutPlanRow).where(db.CutPlanRow.version_id == v.id))
    plan = frozen.plan if frozen else _remaining_plan(v, left) if reused else _stored_plan(v)
    return cuts, plan, reused, unused


def _why_not_cut(s: Session, v: db.VersionRow) -> str | None:
    if v.status != "PRODUCTION_READY":
        return f"R{v.number} belum disetujui. Setujui dulu sebelum menandai lembar yang dipotong."
    newer = s.scalar(select(db.VersionRow.number).where(
        db.VersionRow.project_id == v.project_id, db.VersionRow.number > v.number,
        db.VersionRow.status == "PRODUCTION_READY").order_by(db.VersionRow.number.desc()).limit(1))
    return f"R{newer} sudah disetujui, jadi pemotongan dilanjutkan dari sana." if newer else None


def overview(s: Session, v: db.VersionRow) -> dict:
    cuts, plan, reused, unused = _state(s, v)
    names = material_names(v)
    own = {(c.material_key, c.sheet_no): c for c, _ in cuts if c.version_id == v.id}
    cut_total, to_cut = defaultdict(int), defaultdict(int)
    for c, _ in cuts:
        cut_total[c.material_key] += 1
    for job in plan:
        for sheet in job["sheets"]:
            done = own.get((job["material_key"], sheet["sheet_no"]))
            sheet |= {"cut_id": done and done.id, "cut_at": done and done.created_at}
            to_cut[job["material_key"]] += done is None

    purchases = s.scalars(select(db.PurchaseRow).where(db.PurchaseRow.project_id == v.project_id)
                          .order_by(db.PurchaseRow.day, db.PurchaseRow.created_at)).all()
    bought, info = defaultdict(Decimal), {}
    for p in purchases:
        bought[p.item_key] += p.packs * p.pack_size
        info[p.item_key] = (p.name, p.unit, p.category)

    shopping = []
    for b in v.bom:
        used = Decimal(0)
        need = Decimal(b.quantity)
        if b.category == "Material":
            key = b.sources and next(c.material_key for c in v.components if c.code == b.sources[0])
            used, need = Decimal(cut_total[key]), Decimal(cut_total[key] + to_cut[key])
        # Lembar yang dipotong tanpa catatan pembelian tetap dianggap pernah dimiliki.
        missing, extra = still_to_buy(need, max(bought[b.item_key], used))
        shopping.append({"item_key": b.item_key, "category": b.category, "name": b.name, "unit": b.unit,
                         "need": str(need), "bought": str(bought[b.item_key]), "missing": str(missing),
                         "extra": str(extra), "price": b.price})
    listed = {b.item_key for b in v.bom}
    cut_keys = {f"material:{k}": n for k, n in cut_total.items()}
    for key, qty in bought.items():
        extra = qty - cut_keys.get(key, 0)
        if key not in listed and extra > 0:
            name, unit, category = info[key]
            shopping.append({"item_key": key, "category": category, "name": name, "unit": unit, "need": "0",
                             "bought": str(qty), "missing": "0", "extra": str(extra), "price": None})

    expenses = s.scalars(select(db.ExpenseRow).where(db.ExpenseRow.project_id == v.project_id)
                         .order_by(db.ExpenseRow.day, db.ExpenseRow.created_at)).all()
    tasks = s.scalars(select(db.TaskRow).where(db.TaskRow.project_id == v.project_id).order_by(db.TaskRow.position))
    return {"shopping": shopping, "purchases": [db.as_dict(p) for p in purchases],
            "expenses": [db.as_dict(e) for e in expenses], "tasks": [db.as_dict(t) for t in tasks],
            "cost": _cost(v, purchases, expenses), "cut_blocked": _why_not_cut(s, v),
            "plan": [j | {"name": names[j["material_key"]]} for j in plan],
            "reused": [{"code": n.code, "name": n.name, "quantity": q, "length": n.length, "width": n.width}
                       for n, q in reused],
            "unused": [{"material": names.get(p.material, "material lama"), "name": p.name, "length": p.length,
                        "width": p.width} for p in unused]}


def _cost(v: db.VersionRow, purchases, expenses) -> dict:
    settings = Settings(**v.settings)
    other = settings.other_costs()
    contingency, _ = costing.totals(Decimal(sum(b.total or 0 for b in v.bom)), other)
    rows = []
    for cat in GOODS:
        items = [b for b in v.bom if b.category == cat]
        rows.append({"name": cat, "estimate": sum(b.total or 0 for b in items),
                     "complete": all(b.total is not None for b in items),
                     "actual": sum(p.packs * p.pack_price for p in purchases if p.category == cat)})
    planned = {"labor": settings.labor, "transport": settings.transport, "cutting_service": settings.cutting_service,
               "installation": settings.installation, "other": int(contingency)}
    for key, name in EXPENSES.items():
        rows.append({"name": f"{name} (rencana: cadangan)" if key == "other" else name, "estimate": planned[key],
                     "complete": True, "actual": sum(e.amount for e in expenses if e.category == key)})
    return {"rows": rows, "estimate": sum(r["estimate"] for r in rows), "actual": sum(r["actual"] for r in rows),
            "complete": all(r["complete"] for r in rows)}


def mark_cut(s: Session, v: db.VersionRow, material_key: str, sheet_no: int) -> None:
    if reason := _why_not_cut(s, v):
        raise RuleError(reason)
    cuts, plan, reused, _ = _state(s, v)
    sheet = next((sh for j in plan if j["material_key"] == material_key for sh in j["sheets"]
                  if sh["sheet_no"] == sheet_no), None)
    if sheet is None:
        raise RuleError("Lembar itu tidak ada di pola potong")
    if any(c.version_id == v.id and (c.material_key, c.sheet_no) == (material_key, sheet_no) for c, _ in cuts):
        raise RuleError("Lembar itu sudah ditandai dipotong")
    if reused and not s.scalar(select(db.CutPlanRow.id).where(db.CutPlanRow.version_id == v.id)):
        s.add(db.CutPlanRow(version_id=v.id, plan=plan))
    comps = {c.code: c for c in v.components}
    grain = {m["key"]: m["has_grain"] for m in v.materials.values()}
    pieces = [{"code": p["code"], "name": comps[p["code"]].name, "length": comps[p["code"]].cut_length,
               "width": comps[p["code"]].cut_width, "cross_grain": p["rotated"] and grain[material_key]}
              for p in sheet["placements"]]
    s.add(db.CutRow(project_id=v.project_id, version_id=v.id, material_key=material_key, sheet_no=sheet_no,
                    pieces=pieces))
    s.flush()


def undo_cut(s: Session, cut: db.CutRow) -> None:
    v = s.get(db.VersionRow, cut.version_id)
    cuts = _cuts(s, cut.project_id)
    if any(n > v.number for _, n in cuts):
        raise RuleError(f"Lembar dari revisi yang lebih baru sudah dipotong, jadi catatan R{v.number} tidak bisa dibatalkan")
    s.delete(cut)
    s.flush()
    if not any(c.version_id == v.id for c, _ in cuts if c.id != cut.id):
        frozen = s.scalar(select(db.CutPlanRow).where(db.CutPlanRow.version_id == v.id))
        if frozen:
            s.delete(frozen)


def buy(s: Session, v: db.VersionRow, item_key: str, packs: int, pack_size: int, pack_price: int, source: str, day,
        save_price: bool) -> db.PurchaseRow:
    b = next((b for b in v.bom if b.item_key == item_key), None)
    if b is None:
        raise RuleError(f"Barang itu tidak ada di BOM R{v.number}")
    row = db.PurchaseRow(project_id=v.project_id, item_key=item_key, category=b.category, name=b.name, unit=b.unit,
                         packs=packs, pack_size=pack_size, pack_price=pack_price, source=source, day=day)
    s.add(row)
    if save_price:
        s.add(db.PriceRow(item_key=item_key, amount=pack_price, pack_size=pack_size, source=source, day=day,
                          basis="verified"))
    s.flush()
    return row
