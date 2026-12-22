"""API HTTP untuk satu pengguna di laptopnya sendiri. Tanpa login, jadi hanya boleh mendengarkan di 127.0.0.1."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from . import __version__, db, service
from .engine import cutting


def session(request: Request):
    with request.app.state.sessions.begin() as s:
        yield s


#: scope="function": transaksi di-commit sebelum jawaban dikirim, jadi galat commit tetap terlihat.
S = Annotated[Session, Depends(session, scope="function")]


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


class ApproveIn(In):
    acknowledged: list[str] = []


def _row(r, *skip) -> dict:
    return {a.key: getattr(r, a.key) for a in r.__mapper__.column_attrs if a.key not in skip}


def _version(v: db.VersionRow, full: bool = True) -> dict:
    out = _row(v)
    out["cost_total"] = sum(b.total or 0 for b in v.bom)
    out["missing_prices"] = [b.item_key for b in v.bom if b.total is None]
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
        return [_row(p) | {"versions": [_version(v, full=False) for v in p.versions]} for p in rows]

    @app.post("/api/projects", status_code=201)
    def add_project(body: ProjectIn, s: S):
        p = db.ProjectRow(**body.model_dump())
        s.add(p)
        s.flush()
        return _row(p)

    @app.delete("/api/projects/{id_}", status_code=204)
    def archive_project(id_: str, s: S):
        get(s, db.ProjectRow, id_).archived = True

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
    return app


def main():
    import uvicorn
    uvicorn.run(create_app(), host="127.0.0.1", port=8321)


if __name__ == "__main__":
    main()
