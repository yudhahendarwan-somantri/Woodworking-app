"""API HTTP untuk satu pengguna di laptopnya sendiri. Tanpa login, jadi hanya boleh mendengarkan di 127.0.0.1."""
from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from . import __version__, db, progress, service
from .engine import cutting


def session(request: Request):
    with request.app.state.sessions.begin() as s:
        yield s


#: scope="function": transaksi di-commit sebelum jawaban dikirim, jadi galat commit tetap terlihat.
S = Annotated[Session, Depends(session, scope="function")]


#: Hasil `npm run build` di folder web/, ikut disimpan di repo supaya laptop tidak perlu Node.
WEB = Path(__file__).parent / "static"


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MaterialIn(In):
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=40)
    form: Literal["sheet", "strip"] = "sheet"
    nominal_thickness: float = Field(gt=0, le=100)
    measured_thickness: float | None = Field(None, gt=0, le=100)
    stock_length: float = Field(2440, gt=0, le=10000)
    stock_width: float = Field(1220, gt=0, le=10000)
    cover_width: float | None = Field(None, gt=0)
    has_grain: bool = True
    e_modulus: float | None = Field(None, gt=0, le=30000)
    density: float | None = Field(None, gt=0, le=2000)
    properties_verified: bool = False

    @model_validator(mode="after")
    def _plausible(self):
        m = self.measured_thickness
        if m and abs(m - self.nominal_thickness) > 0.2 * self.nominal_thickness:
            raise ValueError("Tebal terukur berbeda lebih dari 20% dari tebal nominal; periksa lagi ukurannya")
        if self.form == "strip" and not self.cover_width:
            raise ValueError("Material batang memerlukan cover_width")
        return self


def _ply(t: float) -> dict:
    return {"name": f"Multipleks {t:g} mm", "category": "Multipleks", "nominal_thickness": t, "e_modulus": 5500}


STARTER = [*(_ply(t) for t in (18, 15, 12, 9, 6, 3)),
           {"name": "MDF 18 mm", "category": "MDF", "nominal_thickness": 18, "has_grain": False},
           {"name": "Blockboard 18 mm", "category": "Blockboard", "nominal_thickness": 18},
           {"name": "Panel WPC 2900 × 160 × 12 mm", "category": "WPC", "form": "strip", "nominal_thickness": 12,
            "stock_length": 2900, "stock_width": 160, "cover_width": 150}]


class PriceIn(In):
    item_key: str = Field(min_length=1)
    amount: int = Field(gt=0, description="Rupiah per satuan beli")
    pack_size: int = Field(1, ge=1)
    source: str = Field(min_length=1, description="Toko, nota, atau tautan")
    day: date
    basis: Literal["verified", "estimated"]


class ProjectIn(In):
    name: str = Field(min_length=1, max_length=120)
    budget: int | None = Field(None, ge=0)


class VersionIn(In):
    params: dict
    materials: dict[str, str] = Field(description="peran -> id material")
    settings: service.Settings = service.Settings()
    note: str = ""


class PreviewIn(In):
    params: dict
    materials: dict[str, str]
    trim: float = Field(10, ge=0, le=100)


class ApproveIn(In):
    acknowledged: list[str] = []


class PurchaseIn(In):
    item_key: str
    packs: int = Field(ge=1)
    pack_size: int = Field(1, ge=1)
    pack_price: int = Field(ge=0)
    source: str = Field(min_length=1)
    day: date
    save_price: bool = True


class ExpenseIn(In):
    category: Literal["labor", "transport", "cutting_service", "installation", "other"]
    amount: int = Field(gt=0)
    note: str = Field("", max_length=300)
    day: date


class TaskIn(In):
    name: str = Field(min_length=1, max_length=120)
    done: bool = False
    estimated_hours: float | None = Field(None, ge=0, le=10000)
    actual_hours: float | None = Field(None, ge=0, le=10000)
    note: str = Field("", max_length=2000)


class OrderIn(In):
    ids: list[str]


class CutIn(In):
    material_key: str
    sheet_no: int


_row = db.as_dict


def _version(v: db.VersionRow, full: bool = True) -> dict:
    out = _row(v)
    out["cost"] = service.cost_summary(v)
    if full:
        codes = {c.id: c.code for c in v.components}
        out["components"] = [_row(c, "version_id") for c in v.components]
        out["checks"] = [_row(c, "version_id") for c in v.checks]
        out["bom"] = [_row(b, "version_id") for b in v.bom]
        out["cutting"] = [_row(j, "version_id") | {"patterns": [
            _row(p, "version_id") | {"placements": [_row(q, "version_id") | {"code": codes[q.component_id]}
                                                    for q in p.placements]} for p in j.patterns]} for j in v.cutting]
        out["documents"] = [_row(d, "content") for d in v.documents]
    return out


def create_app(path: Path | str | None = None) -> FastAPI:
    path = path or db.default_path()

    @asynccontextmanager
    async def lifespan(app):
        db.migrate(path)
        app.state.sessions = sessionmaker(db.open_engine(path))
        yield

    app = FastAPI(title="Woodcraft Studio", version=__version__, lifespan=lifespan)
    # Menolak situs lain yang mencoba menjangkau server lokal lewat DNS rebinding.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        # Tanpa login, halaman web lain tidak boleh bisa menulis ke server ini lewat browser pengguna.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Asal permintaan ditolak"}, 403)
        return await call_next(request)

    for kind, code in ((service.DesignError, 422), (service.CuttingError, 422), (service.RuleError, 409)):
        app.add_exception_handler(kind, lambda _, e, code=code: JSONResponse({"detail": str(e)}, code))
    app.add_exception_handler(ValidationError, lambda _, e: JSONResponse(
        {"detail": e.errors(include_url=False, include_context=False, include_input=False)}, 422))
    app.add_exception_handler(IntegrityError, lambda _, e: JSONResponse({"detail": "Data bentrok atau sudah ada"}, 409))

    def get(s, model, id_):
        row = s.get(model, id_)
        if row is None:
            raise HTTPException(404, "Tidak ditemukan")
        return row

    @app.get("/api/health")
    def health():
        return {"version": __version__, "strategies": cutting.STRATEGIES}

    @app.get("/api/materials")
    def materials(s: S):
        return [_row(m) for m in s.scalars(select(db.MaterialRow).where(~db.MaterialRow.archived)
                                           .order_by(db.MaterialRow.name))]

    @app.post("/api/materials", status_code=201)
    def add_material(body: MaterialIn, s: S):
        m = db.MaterialRow(**body.model_dump())
        s.add(m)
        s.flush()
        return _row(m)

    @app.put("/api/materials/{id_}")
    def edit_material(id_: str, body: MaterialIn, s: S):
        m = get(s, db.MaterialRow, id_)
        for k, v in body.model_dump().items():
            setattr(m, k, v)
        s.flush()
        return _row(m)

    @app.delete("/api/materials/{id_}", status_code=204)
    def archive_material(id_: str, s: S):
        get(s, db.MaterialRow, id_).archived = True

    @app.post("/api/materials/starter", status_code=201)
    def starter_materials(s: S):
        """Daftar awal ukuran umum. Tebalnya nominal dan kekakuannya asumsi; harga sengaja tidak diisi."""
        have = set(s.scalars(select(db.MaterialRow.name)))
        rows = [db.MaterialRow(**MaterialIn(**m).model_dump()) for m in STARTER if m["name"] not in have]
        s.add_all(rows)
        return {"added": len(rows)}

    @app.get("/api/prices")
    def prices(s: S, item_key: str | None = None):
        q = select(db.PriceRow).order_by(db.PriceRow.day.desc())
        return [_row(p) for p in s.scalars(q.where(db.PriceRow.item_key == item_key) if item_key else q)]

    @app.post("/api/prices", status_code=201)
    def add_price(body: PriceIn, s: S):
        p = db.PriceRow(**body.model_dump())
        s.add(p)
        s.flush()
        return _row(p)

    @app.get("/api/projects")
    def projects(s: S):
        rows = s.scalars(select(db.ProjectRow).where(~db.ProjectRow.archived).order_by(db.ProjectRow.created_at.desc()))
        done = {pid: (n, d) for pid, n, d in s.execute(select(
            db.TaskRow.project_id, func.count(), func.count(db.TaskRow.done_at)).group_by(db.TaskRow.project_id))}
        return [_row(p) | {"tasks_total": done.get(p.id, (0, 0))[0], "tasks_done": done.get(p.id, (0, 0))[1],
                           "versions": [_version(v, full=False) for v in p.versions]} for p in rows]

    @app.post("/api/projects", status_code=201)
    def add_project(body: ProjectIn, s: S):
        p = db.ProjectRow(**body.model_dump())
        s.add(p)
        s.flush()
        s.add_all(progress.default_tasks(p.id))
        return _row(p)

    @app.delete("/api/projects/{id_}", status_code=204)
    def archive_project(id_: str, s: S):
        get(s, db.ProjectRow, id_).archived = True

    @app.put("/api/projects/{id_}")
    def edit_project(id_: str, body: ProjectIn, s: S):
        p = get(s, db.ProjectRow, id_)
        p.name, p.budget = body.name, body.budget
        s.flush()
        return _row(p)

    @app.post("/api/preview")
    def preview(body: PreviewIn, s: S):
        design, checks = service.preview(s, body.params, body.materials, body.trim)
        return {"width": design.width, "height": design.height, "depth": design.depth,
                "checks": [asdict(c) for c in checks],
                "components": [asdict(c) | {"material": c.material.name, "quantity": c.quantity,
                                            "thickness": c.thickness, "cut_length": c.cut_length,
                                            "cut_width": c.cut_width} for c in design.components]}

    @app.post("/api/projects/{id_}/versions", status_code=201)
    def add_version(id_: str, body: VersionIn, s: S):
        return _version(service.create_version(s, get(s, db.ProjectRow, id_), body.params, body.materials,
                                               body.settings, body.note))

    @app.get("/api/versions/{id_}")
    def version(id_: str, s: S):
        return _version(get(s, db.VersionRow, id_))

    @app.post("/api/versions/{id_}/approve")
    def approve(id_: str, body: ApproveIn, s: S):
        return _version(service.approve(s, get(s, db.VersionRow, id_), body.acknowledged))

    @app.post("/api/versions/{id_}/reprice")
    def reprice(id_: str, s: S):
        return _version(service.reprice(s, get(s, db.VersionRow, id_)))

    @app.get("/api/versions/{a}/compare/{b}")
    def compare(a: str, b: str, s: S):
        return service.compare(get(s, db.VersionRow, a), get(s, db.VersionRow, b))

    @app.get("/api/versions/{id_}/documents/{kind}")
    def document(id_: str, kind: Literal["pdf", "xlsx"], s: S):
        d = next((d for d in get(s, db.VersionRow, id_).documents if d.kind == kind), None)
        if d is None:
            raise HTTPException(404, "Dokumen baru tersedia setelah versi disetujui")
        mime = {"pdf": "application/pdf",
                "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}[kind]
        return Response(d.content, media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="{d.filename}"'})

    @app.get("/api/versions/{id_}/execution")
    def execution(id_: str, s: S):
        return progress.overview(s, get(s, db.VersionRow, id_))

    @app.post("/api/versions/{id_}/purchases", status_code=201)
    def add_purchase(id_: str, body: PurchaseIn, s: S):
        return _row(progress.buy(s, get(s, db.VersionRow, id_), **body.model_dump()))

    @app.delete("/api/purchases/{id_}", status_code=204)
    def delete_purchase(id_: str, s: S):
        s.delete(get(s, db.PurchaseRow, id_))

    @app.post("/api/projects/{id_}/expenses", status_code=201)
    def add_expense(id_: str, body: ExpenseIn, s: S):
        e = db.ExpenseRow(project_id=get(s, db.ProjectRow, id_).id, **body.model_dump())
        s.add(e)
        s.flush()
        return _row(e)

    @app.delete("/api/expenses/{id_}", status_code=204)
    def delete_expense(id_: str, s: S):
        s.delete(get(s, db.ExpenseRow, id_))

    def tasks_of(s, project_id):
        return list(s.scalars(select(db.TaskRow).where(db.TaskRow.project_id == project_id)
                              .order_by(db.TaskRow.position)))

    def fill(t: db.TaskRow, body: TaskIn):
        t.name, t.note = body.name, body.note
        t.estimated_hours, t.actual_hours = body.estimated_hours, body.actual_hours
        t.done_at = (t.done_at or db._now()) if body.done else None

    @app.post("/api/projects/{id_}/tasks", status_code=201)
    def add_task(id_: str, body: TaskIn, s: S):
        t = db.TaskRow(project_id=get(s, db.ProjectRow, id_).id,
                       position=max((x.position for x in tasks_of(s, id_)), default=-1) + 1)
        fill(t, body)
        s.add(t)
        s.flush()
        return _row(t)

    @app.put("/api/tasks/{id_}")
    def edit_task(id_: str, body: TaskIn, s: S):
        t = get(s, db.TaskRow, id_)
        fill(t, body)
        s.flush()
        return _row(t)

    @app.delete("/api/tasks/{id_}", status_code=204)
    def delete_task(id_: str, s: S):
        s.delete(get(s, db.TaskRow, id_))

    @app.put("/api/projects/{id_}/tasks/order", status_code=204)
    def order_tasks(id_: str, body: OrderIn, s: S):
        rows = {t.id: t for t in tasks_of(s, id_)}
        if sorted(body.ids) != sorted(rows):
            raise HTTPException(409, "Daftar tahapan sudah berubah, muat ulang halaman")
        for i, tid in enumerate(body.ids):
            rows[tid].position = i

    @app.post("/api/versions/{id_}/cuts", status_code=204)
    def add_cut(id_: str, body: CutIn, s: S):
        progress.mark_cut(s, get(s, db.VersionRow, id_), body.material_key, body.sheet_no)

    @app.delete("/api/cuts/{id_}", status_code=204)
    def delete_cut(id_: str, s: S):
        progress.undo_cut(s, get(s, db.CutRow, id_))

    if WEB.is_dir():
        app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


def main():
    import socket
    import threading
    import webbrowser

    import uvicorn
    url, show = "http://127.0.0.1:8321", "--no-browser" not in sys.argv
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", 8321)) == 0:
            print(f"Woodcraft Studio atau aplikasi lain sudah berjalan di {url}")
            if show:
                webbrowser.open(url)
            return
    if show:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run(create_app(), host="127.0.0.1", port=8321)


if __name__ == "__main__":
    main()
