"""Template parametrik: parameter + material -> Design. Tidak ada AI dan tidak ada I/O di sini."""
from __future__ import annotations

import math
from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .model import Box, Component, Design, DesignError, EdgeBanding, HardwareItem, Material, Span, mm

SLIDE_LENGTHS = (250, 300, 350, 400, 450, 500, 550)
SCREW_PITCH = 150
BACK_SCREW_PITCH = 150

Mm = Annotated[float, Field(gt=0, le=6000)]


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShelfBay(Params):
    kind: Literal["shelves"] = "shelves"
    shelves: int = Field(0, ge=0, le=12)
    doors: int = Field(0, ge=0, le=2)
    #: Lebar bersih. None = sisa lebar dibagi rata.
    width: Mm | None = None


class DrawerBay(Params):
    kind: Literal["drawers"]
    drawers: int = Field(ge=1, le=8)
    width: Mm | None = None


class CabinetParams(Params):
    template: Literal["cabinet"] = "cabinet"
    width: Mm
    height: Mm
    depth: Mm
    bays: list[Annotated[ShelfBay | DrawerBay, Field(discriminator="kind")]] = Field(min_length=1, max_length=8)
    construction: Literal["top_between_sides", "top_over_sides"] = "top_between_sides"
    plinth_height: float = Field(0, ge=0, le=300)
    plinth_setback: float = Field(40, ge=0, le=150)
    adjustable_shelves: bool = False
    shelf_setback: float = Field(20, ge=0, le=100, description="Mundur rak dari tepi depan, hanya bila ada pintu")
    shelf_load_kg_per_m: float | None = Field(None, gt=0, description="Beban rencana per meter rak")
    front_gap: float = Field(3, ge=1, le=10, description="Celah antar daun pintu atau muka laci")
    door_standoff: float = Field(2, ge=0, le=5, description="Jarak pintu ke badan lemari")
    banding_thickness: float = Field(0, ge=0, le=3)
    slide_clearance: float = Field(13, ge=5, le=30, description="Ruang rel per sisi laci")
    wall_anchor: bool = False


class DeskParams(Params):
    template: Literal["desk"]
    width: Mm
    height: Mm
    depth: Mm
    overhang: float = Field(0, ge=0, le=300)
    rear_panel_height: float = Field(300, ge=60, le=700)
    front_rail_height: float = Field(0, ge=0, le=150)
    top_load_kg_per_m: float | None = Field(None, gt=0)
    banding_thickness: float = Field(0, ge=0, le=3)


class TvWallParams(Params):
    template: Literal["tv_wall"]
    width: Mm
    height: Mm
    wpc_width: Mm
    console_height: Mm
    console_depth: Mm
    console_z: float = Field(200, ge=0, le=1500)
    console_bays: int = Field(3, ge=1, le=8)
    console_load_kg_per_m: float | None = Field(None, gt=0)
    max_backing_width: float = Field(1200, gt=100)
    banding_thickness: float = Field(0, ge=0, le=3)


FurnitureParams = Annotated[CabinetParams | DeskParams | TvWallParams, Field(discriminator="template")]
Materials = dict[str, Material]

#: Peran material yang wajib diisi per template.
ROLES = {"cabinet": ("carcass", "back", "front", "drawer"), "desk": ("carcass",),
         "tv_wall": ("carcass", "back", "wpc")}


def required_roles(p) -> list[str]:
    if p.template != "cabinet":
        return list(ROLES[p.template])
    roles = ["carcass", "back"]
    drawers = any(b.kind == "drawers" for b in p.bays)
    if drawers or any(b.kind == "shelves" and b.doors for b in p.bays):
        roles.append("front")
    if drawers:
        roles.append("drawer")
    return roles


class _Builder:
    def __init__(self, banding: float):
        self.parts: list[Component] = []
        self.hw: list[HardwareItem] = []
        self.banding = banding

    def add(self, name, role, material, length, width, boxes, edges="", locked=True, group="carcass"):
        if length <= 0 or width <= 0:
            raise DesignError(f"{name}: ukuran {mm(length)} × {mm(width)} mm tidak mungkin dibuat")
        for b in boxes:
            dims = sorted((mm(b.dx), mm(b.dy), mm(b.dz)))
            want = sorted((mm(length), mm(width), material.thickness))
            if any(abs(a - c) > 0.11 for a, c in zip(dims, want, strict=True)):
                raise AssertionError(f"{name}: kotak 3D {dims} tidak sama dengan ukuran komponen {want}")
        on = self.banding > 0
        band = EdgeBanding(*(on and e in edges.split() for e in ("l1", "l2", "w1", "w2")))
        c = Component(f"P{len(self.parts) + 1:03d}", name, role, material, mm(length), mm(width), boxes,
                      locked and material.has_grain, band, self.banding if on else 0.0, group)
        self.parts.append(c)
        return c

    def hardware(self, key, name, qty, unit, source):
        if qty > 0:
            self.hw.append(HardwareItem(key, name, int(qty), unit, source))

    def screws(self, joints: int, joint_length: float, thickness: float, source: str):
        per = max(2, math.ceil(joint_length / SCREW_PITCH))
        key, name = (("screw-4x50", "Sekrup kayu 4 × 50 mm") if thickness >= 15
                     else ("screw-3.5x35", "Sekrup kayu 3,5 × 35 mm"))
        self.hardware(key, name, joints * per, "pcs", source)

    def codes(self, group):
        return ", ".join(c.code for c in self.parts if c.group == group)


def hinge_count(door_height: float) -> int:
    """Aturan praktis engsel sendok; tabel pabrikan engsel yang dibeli lebih diutamakan."""
    return 2 if door_height <= 900 else 3 if door_height <= 1600 else 4 if door_height <= 2000 else 5


def _bay_widths(p: CabinetParams, inner: float, t: float) -> list[float]:
    free = inner - t * (len(p.bays) - 1)
    fixed = sum(b.width or 0 for b in p.bays)
    auto = sum(1 for b in p.bays if b.width is None)
    if auto == 0 and abs(fixed - free) > 0.1:
        raise DesignError(f"Jumlah lebar kompartemen {mm(fixed)} mm tidak sama dengan ruang bersih {mm(free)} mm")
    if auto and free - fixed <= 0:
        raise DesignError("Lebar kompartemen melebihi lebar lemari")
    return [b.width if b.width is not None else (free - fixed) / auto for b in p.bays]


def build_cabinet(p: CabinetParams, m: Materials) -> Design:
    b = _Builder(p.banding_thickness)
    car, back = m["carcass"], m["back"]
    t, tb = car.thickness, back.thickness
    fronted = any(x.kind == "drawers" or x.doors for x in p.bays)
    tf = m["front"].thickness if fronted else 0.0
    y0 = tf + p.door_standoff if fronted else 0.0
    pd = p.depth - tb - y0                       # kedalaman panel badan
    over = p.construction == "top_over_sides"
    side_h = p.height - (t if over else 0)
    inner_w = p.width - 2 * t
    z_bottom = p.plinth_height
    z0, z1 = z_bottom + t, p.height - t          # batas dalam, bawah dan atas
    if min(pd, inner_w, z1 - z0) <= 0:
        raise DesignError("Ukuran luar terlalu kecil untuk ketebalan material yang dipilih")

    b.add("Panel samping", "side", car, side_h, pd,
          [Box(0, y0, 0, t, pd, side_h), Box(p.width - t, y0, 0, t, pd, side_h)], "l1")
    if over:
        b.add("Panel atas", "top", car, p.width, pd, [Box(0, y0, p.height - t, p.width, pd, t)], "l1 w1 w2")
    else:
        b.add("Panel atas", "top", car, inner_w, pd, [Box(t, y0, z1, inner_w, pd, t)], "l1")
    b.add("Panel bawah", "bottom", car, inner_w, pd, [Box(t, y0, z_bottom, inner_w, pd, t)], "l1")
    b.screws(4, pd, t, "sambungan samping–atas–bawah")
    if p.plinth_height:
        b.add("Plint depan", "plinth", car, inner_w, p.plinth_height,
              [Box(t, y0 + p.plinth_setback, 0, inner_w, t, p.plinth_height)])
        b.screws(2, p.plinth_height, t, "sambungan plint")

    widths = _bay_widths(p, inner_w, t)
    starts, x = [], t
    for w in widths:
        starts.append(x)
        x += w + t
    if len(widths) > 1:
        b.add("Sekat tegak", "divider", car, z1 - z0, pd,
              [Box(s - t, y0, z0, t, pd, z1 - z0) for s in starts[1:]], "l1")
        b.screws(2 * (len(widths) - 1), pd, t, "sambungan sekat")

    b.add("Panel belakang", "back", back, p.height - z_bottom, p.width,
          [Box(0, p.depth - tb, z_bottom, p.width, tb, p.height - z_bottom)], locked=False, group="back")
    b.hardware("screw-3.5x25", "Sekrup kayu 3,5 × 25 mm",
               math.ceil(2 * (p.width + p.height - z_bottom) / BACK_SCREW_PITCH), "pcs", b.parts[-1].code)

    spans, doors, failures = [], [], []
    front_z0, front_z1 = z_bottom, p.height
    for i, (bay, w, s) in enumerate(zip(p.bays, widths, starts, strict=True), 1):
        # Muka menutup badan sampai setengah tebal sekat, atau sampai tepi luar panel samping.
        fx0 = 0.0 if i == 1 else s - t / 2 + p.front_gap / 2
        fx1 = p.width if i == len(widths) else s + w + t / 2 - p.front_gap / 2
        if bay.kind == "shelves":
            if bay.shelves:
                sd = pd - (p.shelf_setback if bay.doors else 0)
                c = 1.0 if p.adjustable_shelves else 0.0
                step = (z1 - z0 - bay.shelves * t) / (bay.shelves + 1)
                sy = y0 + (p.shelf_setback if bay.doors else 0)
                shelf = b.add(f"Rak kompartemen {i}", "shelf", car, w - 2 * c, sd,
                              [Box(s + c, sy, z0 + step * (k + 1) + t * k, w - 2 * c, sd, t)
                               for k in range(bay.shelves)], "l1", group="shelf")
                if p.adjustable_shelves:
                    b.hardware("shelf-pin", "Pin rak 5 mm", 4 * bay.shelves, "pcs", shelf.code)
                else:
                    b.screws(2 * bay.shelves, sd, t, shelf.code)
                spans.append(Span(shelf.code, w, sd, p.shelf_load_kg_per_m or 0, car))
            if bay.doors:
                dw = (fx1 - fx0 - p.front_gap * (bay.doors - 1)) / bay.doors
                dh = front_z1 - front_z0
                d = b.add(f"Pintu kompartemen {i}", "door", m["front"], dh, dw,
                          [Box(fx0 + k * (dw + p.front_gap), 0, front_z0, dw, tf, dh) for k in range(bay.doors)],
                          "l1 l2 w1 w2", group="front")
                doors.append((d.code, dw, dh))
                b.hardware("hinge-overlay", "Engsel sendok", hinge_count(dh) * bay.doors, "pcs", d.code)
                b.hardware("handle", "Tarikan", bay.doors, "pcs", d.code)
        else:
            _drawers(b, p, m, i, bay.drawers, s, w, fx0, fx1, y0, pd, z0, z1, front_z0, front_z1, failures)

    if p.wall_anchor:
        b.hardware("wall-anchor", "Siku pengikat dinding + angkur", 2, "set", "pengaman anti-terguling")
    steps = ["Ukur tebal nyata setiap lembar, lalu cocokkan dengan tebal terukur di daftar material.",
             f"Tandai dan bor sambungan badan pada {b.codes('carcass')}.",
             f"Rakit badan rebah di lantai: {b.codes('carcass')}. Pakai lem dan sekrup.",
             "Samakan kedua diagonal badan sebelum lem mengering.",
             f"Pasang panel belakang {b.codes('back')} untuk mengunci kesikuan."]
    if b.codes("shelf"):
        steps.append(f"Pasang rak {b.codes('shelf')}.")
    if b.codes("drawer"):
        steps.append(f"Rakit kotak laci {b.codes('drawer')}, lalu pasang rel.")
    if p.wall_anchor:
        steps.append("Berdirikan lemari dan ikat ke dinding sebelum diisi.")
    if b.codes("front"):
        steps.append(f"Pasang dan setel muka {b.codes('front')} dengan celah {p.front_gap:g} mm.")
    return Design("cabinet", p.width, p.height, p.depth, b.parts, b.hw, spans, steps, doors,
                  moving_fronts=fronted, wall_anchor=p.wall_anchor, template_failures=failures)


def _drawers(b, p, m, i, n, s, w, fx0, fx1, y0, pd, z0, z1, fz0, fz1, failures):
    front, dm, bot = m["front"], m["drawer"], m["back"]
    slide = max((x for x in SLIDE_LENGTHS if x <= pd - 10), default=None)
    if slide is None:
        failures.append(("Rel laci", f"Kedalaman badan {mm(pd)} mm tidak muat rel terpendek {SLIDE_LENGTHS[0]} mm"))
        return
    fh = (fz1 - fz0 - p.front_gap * (n - 1)) / n
    fw = fx1 - fx0
    zs = [fz0 + k * (fh + p.front_gap) for k in range(n)]
    f = b.add(f"Muka laci kompartemen {i}", "drawer_front", front, fw, fh,
              [Box(fx0, 0, z, fw, front.thickness, fh) for z in zs], "l1 l2 w1 w2", group="front")
    bw = w - 2 * p.slide_clearance
    lows = [max(z + 20, z0 + 10) for z in zs]
    # Semua kotak laci dibuat sama tinggi supaya potongannya seragam.
    bh = min(min(z + fh - 20, z1 - 10) - lo for z, lo in zip(zs, lows, strict=True)) - bot.thickness
    bh = math.floor(bh / 5) * 5
    if bh < 50:
        raise DesignError(f"Kompartemen {i}: tinggi kotak laci tinggal {mm(bh)} mm, kurangi jumlah laci")
    td, bx, by = dm.thickness, s + p.slide_clearance, y0
    body = [lo + bot.thickness for lo in lows]
    # Badan lemari mulai di y0; kotak laci menempel ke belakang muka laci lewat celah standoff.
    b.add(f"Sisi laci kompartemen {i}", "drawer_side", dm, slide, bh,
          [Box(x, by, z, td, slide, bh) for z in body for x in (bx, bx + bw - td)], locked=False, group="drawer")
    b.add(f"Depan-belakang laci kompartemen {i}", "drawer_end", dm, bw - 2 * td, bh,
          [Box(bx + td, y, z, bw - 2 * td, td, bh) for z in body for y in (by, by + slide - td)],
          locked=False, group="drawer")
    b.add(f"Dasar laci kompartemen {i}", "drawer_bottom", bot, bw, slide,
          [Box(bx, by, lo, bw, slide, bot.thickness) for lo in lows], locked=False, group="drawer")
    b.hardware(f"slide-{slide}", f"Rel laci {slide} mm", n, "pasang", f.code)
    b.hardware("handle", "Tarikan", n, "pcs", f.code)
    b.screws(4 * n, bh, td, f"kotak laci kompartemen {i}")


def build_desk(p: DeskParams, m: Materials) -> Design:
    b = _Builder(p.banding_thickness)
    car = m["carcass"]
    t = car.thickness
    leg_h, inner = p.height - t, p.width - 2 * p.overhang - 2 * t
    if inner <= 0 or leg_h <= p.rear_panel_height:
        raise DesignError("Ukuran meja tidak menyisakan ruang di antara kaki")
    b.add("Daun meja", "top", car, p.width, p.depth, [Box(0, 0, leg_h, p.width, p.depth, t)], "l1 l2 w1 w2",
          group="top")
    b.add("Kaki panel", "side", car, leg_h, p.depth,
          [Box(p.overhang, 0, 0, t, p.depth, leg_h),
           Box(p.width - p.overhang - t, 0, 0, t, p.depth, leg_h)], "l1 l2")
    x = p.overhang + t
    b.add("Panel pengaku belakang", "stretcher", car, inner, p.rear_panel_height,
          [Box(x, p.depth - t, leg_h - p.rear_panel_height, inner, t, p.rear_panel_height)], "l1")
    inertia = 0.0  # tanpa balok depan, tepi depan hanya ditahan daun meja
    b.screws(2, p.depth, t, "daun meja–kaki")
    b.screws(2, p.rear_panel_height, t, "pengaku belakang")
    b.screws(1, inner, t, "daun meja–pengaku")
    if p.front_rail_height:
        b.add("Balok depan", "stretcher", car, inner, p.front_rail_height,
              [Box(x, 0, leg_h - p.front_rail_height, inner, t, p.front_rail_height)], "l1")
        b.screws(3, max(p.front_rail_height, inner / 3), t, "balok depan")
        inertia = t * p.front_rail_height**3 / 12
    # Tepi depan diperiksa sebagai setengah lebar meja yang memikul setengah beban.
    load = (p.top_load_kg_per_m or 0) / 2
    spans = [Span("P001", inner, p.depth / 2, load, car, inertia)]
    steps = [f"Bor dan rakit rangka {b.codes('carcass')} dengan lem dan sekrup.",
             "Samakan kedua diagonal rangka sebelum lem mengering.",
             f"Pasang daun meja {b.codes('top')} dari bawah."]
    return Design("desk", p.width, p.height, p.depth, b.parts, b.hw, spans, steps)


def build_tv_wall(p: TvWallParams, m: Materials) -> Design:
    b = _Builder(p.banding_thickness)
    car, back, wpc = m["carcass"], m["back"], m["wpc"]
    if wpc.form != "strip" or not wpc.cover_width:
        raise DesignError("Material WPC harus bertipe batang dan punya lebar efektif")
    if p.wpc_width > p.width:
        raise DesignError("Bidang WPC lebih lebar daripada dinding TV")
    if p.console_z + p.console_height > p.height:
        raise DesignError("Konsol lebih tinggi daripada panel dinding")
    t, tb, tw = car.thickness, back.thickness, wpc.thickness
    depth = p.console_depth + tw + tb
    n = math.ceil(p.width / p.max_backing_width)
    bw = p.width / n
    b.add("Panel dasar dinding", "backing", back, p.height, bw,
          [Box(k * bw, depth - tb, 0, bw, tb, p.height) for k in range(n)], group="back")
    x0 = (p.width - p.wpc_width) / 2
    full = int(p.wpc_width // wpc.cover_width)
    rest = mm(p.wpc_width - full * wpc.cover_width)
    if full:
        b.add("Bilah WPC", "wpc", wpc, p.height, wpc.cover_width,
              [Box(x0 + k * wpc.cover_width, depth - tb - tw, 0, wpc.cover_width, tw, p.height)
               for k in range(full)], group="wpc")
    if rest >= 1:
        b.add("Bilah WPC tepi (dibelah)", "wpc", wpc, p.height, rest,
              [Box(x0 + full * wpc.cover_width, depth - tb - tw, 0, rest, tw, p.height)], group="wpc")
    z, h, cd, inner = p.console_z, p.console_height, p.console_depth, p.width - 2 * t
    b.add("Konsol atas", "top", car, inner, cd, [Box(t, 0, z + h - t, inner, cd, t)], "l1")
    top_code = b.parts[-1].code
    b.add("Konsol bawah", "bottom", car, inner, cd, [Box(t, 0, z, inner, cd, t)], "l1")
    b.add("Konsol samping", "side", car, cd, h, [Box(0, 0, z, t, cd, h), Box(p.width - t, 0, z, t, cd, h)],
          "w1", locked=False)
    b.screws(4, cd, t, "sudut konsol")
    bay = (inner - t * (p.console_bays - 1)) / p.console_bays
    if p.console_bays > 1:
        b.add("Konsol sekat", "divider", car, cd, h - 2 * t,
              [Box(t + (k + 1) * bay + k * t, 0, z + t, t, cd, h - 2 * t) for k in range(p.console_bays - 1)],
              "w1", locked=False)
        b.screws(2 * (p.console_bays - 1), cd, t, "sekat konsol")
    b.hardware("wall-anchor", "Siku pengikat dinding + angkur", 2 * (p.console_bays + 1), "set", "konsol ke dinding")
    spans = [Span(top_code, bay, cd, p.console_load_kg_per_m or 0, car)]
    steps = ["Periksa jenis dinding dan jalur kabel sebelum mengebor.",
             f"Pasang panel dasar {b.codes('back')} rata dan tegak.",
             f"Pasang bilah WPC {b.codes('wpc')} mulai dari satu tepi.",
             f"Rakit konsol {b.codes('carcass')} di lantai, lalu gantung pada siku dinding."]
    return Design("tv_wall", p.width, p.height, depth, b.parts, b.hw, spans, steps, wall_anchor=True,
                  freestanding=False)


BUILDERS: dict[str, Callable] = {"cabinet": build_cabinet, "desk": build_desk, "tv_wall": build_tv_wall}


def build(params, materials: Materials) -> Design:
    missing = [r for r in required_roles(params) if r not in materials]
    if missing:
        raise DesignError(f"Material belum dipilih untuk: {', '.join(missing)}")
    for role in required_roles(params):
        if role != "wpc" and materials[role].form != "sheet":
            raise DesignError(f"Material untuk {role} harus berupa lembaran")
    return BUILDERS[params.template](params, materials)
