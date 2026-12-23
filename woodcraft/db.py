"""Skema data. Satu file SQLite; SQLAlchemy menjaga pintu ke PostgreSQL tetap terbuka."""
from __future__ import annotations

import os
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from typing import ClassVar

from sqlalchemy import (
    JSON,
    DateTime,
    Engine,
    ForeignKey,
    LargeBinary,
    TypeDecorator,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _id() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class UtcDateTime(TypeDecorator):
    """SQLite membuang zona waktu; kembalikan sebagai UTC supaya tidak terbaca sebagai jam lokal."""
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value and value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return value and value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {datetime: UtcDateTime, dict: JSON, list: JSON}


class Row(Base):
    __abstract__ = True
    id: Mapped[str] = mapped_column(primary_key=True, default=_id)
    created_at: Mapped[datetime] = mapped_column(default=_now)


class MaterialRow(Row):
    __tablename__ = "materials"
    name: Mapped[str] = mapped_column(unique=True)
    category: Mapped[str]
    form: Mapped[str] = mapped_column(default="sheet")
    nominal_thickness: Mapped[float]
    measured_thickness: Mapped[float | None]
    stock_length: Mapped[float]
    stock_width: Mapped[float]
    cover_width: Mapped[float | None]
    has_grain: Mapped[bool] = mapped_column(default=True)
    e_modulus: Mapped[float | None]
    density: Mapped[float | None]
    properties_verified: Mapped[bool] = mapped_column(default=False)
    archived: Mapped[bool] = mapped_column(default=False)


class PriceRow(Row):
    """Riwayat harga: hanya ditambah, tidak pernah diubah. item_key = kunci baris BOM."""
    __tablename__ = "prices"
    item_key: Mapped[str] = mapped_column(index=True)
    amount: Mapped[int]
    pack_size: Mapped[int] = mapped_column(default=1)
    source: Mapped[str]
    day: Mapped[date]
    basis: Mapped[str]


class ProjectRow(Row):
    __tablename__ = "projects"
    name: Mapped[str]
    budget: Mapped[int | None]
    archived: Mapped[bool] = mapped_column(default=False)
    versions: Mapped[list[VersionRow]] = relationship(back_populates="project", order_by="VersionRow.number")


class VersionRow(Row):
    __tablename__ = "design_versions"
    __table_args__ = (UniqueConstraint("project_id", "number"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    number: Mapped[int]
    status: Mapped[str]  # CONCEPT | VALIDATED | PRODUCTION_READY
    engine_version: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    params: Mapped[dict]
    #: Salinan material dan harga saat versi dibuat, supaya perubahan kemudian tidak menyentuh versi ini.
    materials: Mapped[dict]
    settings: Mapped[dict]
    approved_at: Mapped[datetime | None]
    acknowledged: Mapped[list] = mapped_column(default=list)
    project: Mapped[ProjectRow] = relationship(back_populates="versions")
    components: Mapped[list[ComponentRow]] = relationship(order_by="ComponentRow.code")
    checks: Mapped[list[CheckRow]] = relationship(order_by="CheckRow.position")
    bom: Mapped[list[BomRow]] = relationship(order_by="BomRow.position")
    cutting: Mapped[list[CuttingJobRow]] = relationship(order_by="CuttingJobRow.position")
    documents: Mapped[list[DocumentRow]] = relationship()


class _Child(Row):
    __abstract__ = True
    version_id: Mapped[str] = mapped_column(ForeignKey("design_versions.id"), index=True)


class ComponentRow(_Child):
    __tablename__ = "components"
    __table_args__ = (UniqueConstraint("version_id", "code"),)
    code: Mapped[str]
    name: Mapped[str]
    role: Mapped[str]
    group: Mapped[str] = mapped_column("assembly_group")
    material_key: Mapped[str]
    quantity: Mapped[int]
    length: Mapped[float]
    width: Mapped[float]
    thickness: Mapped[float]
    cut_length: Mapped[float]
    cut_width: Mapped[float]
    grain_locked: Mapped[bool]
    banding: Mapped[dict]
    boxes: Mapped[list]


class CheckRow(_Child):
    __tablename__ = "checks"
    position: Mapped[int]
    name: Mapped[str]
    status: Mapped[str]
    basis: Mapped[str]
    message: Mapped[str]


class BomRow(_Child):
    __tablename__ = "bom_items"
    position: Mapped[int]
    item_key: Mapped[str]
    category: Mapped[str]
    name: Mapped[str]
    quantity: Mapped[str]  # Decimal sebagai teks: SQLite tidak punya tipe desimal
    unit: Mapped[str]
    basis: Mapped[str]
    sources: Mapped[list]
    buy_quantity: Mapped[int]
    price: Mapped[dict | None]
    total: Mapped[int | None]


class CuttingJobRow(_Child):
    __tablename__ = "cutting_jobs"
    position: Mapped[int]
    material_key: Mapped[str]
    form: Mapped[str]
    kerf: Mapped[float]
    trim: Mapped[float]
    strategy: Mapped[str]
    quality: Mapped[str]
    lower_bound: Mapped[int]
    utilization: Mapped[float | None]
    scrap_percent: Mapped[float | None]
    patterns: Mapped[list[PatternRow]] = relationship(order_by="PatternRow.sheet_no")


class PatternRow(_Child):
    __tablename__ = "cutting_patterns"
    job_id: Mapped[str] = mapped_column(ForeignKey("cutting_jobs.id"), index=True)
    sheet_no: Mapped[int]
    cuts: Mapped[list]
    offcuts: Mapped[list]
    placements: Mapped[list[PlacementRow]] = relationship(order_by="PlacementRow.position")


class PlacementRow(_Child):
    __tablename__ = "cutting_placements"
    pattern_id: Mapped[str] = mapped_column(ForeignKey("cutting_patterns.id"), index=True)
    component_id: Mapped[str] = mapped_column(ForeignKey("components.id"))
    position: Mapped[int]
    x: Mapped[float]
    y: Mapped[float]
    length: Mapped[float]
    width: Mapped[float]
    rotated: Mapped[bool]


class DocumentRow(_Child):
    """Dokumen disimpan sebagai file jadi, tidak dibuat ulang, sehingga tidak bisa berubah diam-diam."""
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("version_id", "kind"),)
    kind: Mapped[str]
    filename: Mapped[str]
    sha256: Mapped[str]
    content: Mapped[bytes] = mapped_column(LargeBinary)




class _ProjectChild(Row):
    """Kejadian nyata menempel ke proyek, bukan ke versi, karena tidak ikut batal saat desain direvisi."""
    __abstract__ = True
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)


class PurchaseRow(_ProjectChild):
    __tablename__ = "purchases"
    item_key: Mapped[str]
    category: Mapped[str]
    name: Mapped[str]
    unit: Mapped[str]
    packs: Mapped[int]
    pack_size: Mapped[int]
    pack_price: Mapped[int]
    source: Mapped[str]
    day: Mapped[date]


class ExpenseRow(_ProjectChild):
    __tablename__ = "expenses"
    category: Mapped[str]
    amount: Mapped[int]
    note: Mapped[str] = mapped_column(default="")
    day: Mapped[date]


class TaskRow(_ProjectChild):
    __tablename__ = "tasks"
    position: Mapped[int]
    name: Mapped[str]
    done_at: Mapped[datetime | None]
    estimated_hours: Mapped[float | None]
    actual_hours: Mapped[float | None]
    note: Mapped[str] = mapped_column(default="")


class CutRow(_ProjectChild):
    """Satu lembar atau batang yang sudah dipotong, beserta panel yang dihasilkannya."""
    __tablename__ = "sheet_cuts"
    __table_args__ = (UniqueConstraint("version_id", "material_key", "sheet_no"),)
    version_id: Mapped[str] = mapped_column(ForeignKey("design_versions.id"))
    material_key: Mapped[str]
    sheet_no: Mapped[int]
    pieces: Mapped[list]


class CutPlanRow(Row):
    """Pola potong sisa pekerjaan, dibekukan saat lembar pertamanya dipotong."""
    __tablename__ = "remaining_plans"
    version_id: Mapped[str] = mapped_column(ForeignKey("design_versions.id"), unique=True)
    plan: Mapped[list]


def as_dict(r: Base, *skip: str) -> dict:
    return {a.key: getattr(r, a.key) for a in r.__mapper__.column_attrs if a.key not in skip}


def default_path() -> Path:
    return Path(os.environ.get("WOODCRAFT_DB", Path.home() / "WoodcraftStudio" / "woodcraft.db"))


def open_engine(path: Path | str) -> Engine:
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def _pragma(conn, _):
        conn.execute("PRAGMA foreign_keys = ON")
    return engine


def migrate(path: Path | str) -> None:
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.attributes["db_path"] = str(path)
    _backup_if_outdated(Path(path), ScriptDirectory.from_config(cfg).get_current_head())
    command.upgrade(cfg, "head")


def _backup_if_outdated(path: Path, head: str) -> None:
    """Salin database sebelum skemanya diubah, supaya pembaruan yang gagal tidak menghilangkan data."""
    if not path.exists():
        return
    with closing(sqlite3.connect(path)) as src:
        if not src.execute("SELECT 1 FROM sqlite_master WHERE name = 'alembic_version'").fetchone():
            return
        now = src.execute("SELECT version_num FROM alembic_version").fetchone()
        if not now or now[0] == head:
            return
        target = path.with_name(f"{path.stem}-cadangan-{datetime.now():%Y%m%d-%H%M%S}{path.suffix}")
        with closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
