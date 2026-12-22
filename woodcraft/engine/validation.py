"""Pemeriksaan teknik. Geometri yang lolos tidak membuktikan kekuatan struktur."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from .model import Basis, Design, Status

GRAVITY = 9.80665
#: Batas lendutan 0,02 inci per kaki dan rambatan +50%: https://woodbin.com/calcs/sagulator/
SAG_LIMIT_PER_MM = 0.02 / 12
CREEP = 1.5
#: Lemari setinggi ini atau lebih yang punya pintu/laci wajib diikat ke dinding.
ANCHOR_HEIGHT = 686
ANCHOR_RATIO = 3.0
TOL = 0.05


@dataclass(frozen=True)
class Check:
    name: str
    status: Status
    message: str
    basis: Basis = Basis.CALCULATED


def _n(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def sag(span) -> float:
    """Lendutan tengah jangka panjang (mm), balok dua tumpuan sederhana dengan beban merata."""
    w = span.load_kg_per_m * GRAVITY / 1000
    inertia = span.depth * span.material.thickness**3 / 12 + span.stiffener_inertia
    return CREEP * 5 * w * span.span**4 / (384 * span.material.e_modulus * inertia)


def check_fits_stock(design: Design, trim: float) -> list[Check]:
    bad = []
    for c in design.components:
        m = c.material
        if m.form == "strip":
            if c.cut_length > m.stock_length:
                bad.append(f"{c.code} {c.cut_length:g} mm > batang {m.stock_length:g} mm")
            continue
        sl, sw = m.stock_length - 2 * trim, m.stock_width - 2 * trim
        fits = (c.cut_length <= sl and c.cut_width <= sw) or (
            not c.grain_locked and c.cut_width <= sl and c.cut_length <= sw)
        if not fits:
            bad.append(f"{c.code} {c.cut_length:g} × {c.cut_width:g} mm tidak muat di {sl:g} × {sw:g} mm")
    if bad:
        return [Check("Ukuran terhadap lembaran", Status.FAIL, "; ".join(bad))]
    return [Check("Ukuran terhadap lembaran", Status.PASS, "Semua komponen muat di lembaran atau batangnya")]


def check_collisions(design: Design) -> list[Check]:
    placed = [(c.code, box) for c in design.components for box in c.boxes]
    hits = [f"{a} menembus {b}" for (a, ba), (b, bb) in combinations(placed, 2)
            if min(ba.overlap(bb)) > TOL]
    outside = [code for code, b in placed
               if min(b.x, b.y, b.z) < -TOL or b.x + b.dx > design.width + TOL
               or b.y + b.dy > design.depth + TOL or b.z + b.dz > design.height + TOL]
    out = [Check("Komponen saling menembus", Status.FAIL, "; ".join(sorted(set(hits)))) if hits else
           Check("Komponen saling menembus", Status.PASS, f"{len(placed)} kotak diperiksa berpasangan")]
    out.append(Check("Ukuran luar", Status.FAIL, "Keluar dari ukuran luar: " + ", ".join(sorted(set(outside))))
               if outside else Check("Ukuran luar", Status.PASS, "Semua komponen di dalam ukuran luar"))
    return out


def check_sag(design: Design) -> list[Check]:
    out = []
    for s in design.spans:
        name = f"Lendutan {s.code}"
        if not s.load_kg_per_m:
            out.append(Check(name, Status.NOT_VERIFIED, "Beban rencana belum diisi"))
            continue
        if not s.material.e_modulus:
            out.append(Check(name, Status.NOT_VERIFIED, f"Kekakuan {s.material.name} belum diketahui"))
            continue
        d, limit = sag(s), s.span * SAG_LIMIT_PER_MM
        basis = Basis.CALCULATED if s.material.properties_verified else Basis.ESTIMATED
        text = f"{_n(d)} mm jangka panjang pada bentang {s.span:.0f} mm, batas {_n(limit)} mm"
        out.append(Check(name, Status.PASS if d <= limit else Status.FAIL, text, basis))
    return out


def check_tipping(design: Design) -> list[Check]:
    if not design.freestanding:
        return [Check("Pengikatan ke dinding", Status.NOT_VERIFIED,
                      "Kekuatan dinding, angkur, dan siku harus diperiksa di lokasi")]
    ratio = design.height / design.depth
    needs = ratio >= ANCHOR_RATIO or (design.moving_fronts and design.height >= ANCHOR_HEIGHT)
    if not needs:
        return [Check("Risiko terguling", Status.PASS, f"Tinggi/kedalaman {_n(ratio)}, di bawah {ANCHOR_RATIO:g}",
                      Basis.ESTIMATED)]
    if not design.wall_anchor:
        return [Check("Risiko terguling", Status.FAIL,
                      f"Tinggi/kedalaman {_n(ratio)}; wajib diikat ke dinding", Basis.ESTIMATED)]
    return [Check("Risiko terguling", Status.WARNING,
                  f"Tinggi/kedalaman {_n(ratio)}; ikat ke dinding dan periksa kekuatan dindingnya", Basis.ESTIMATED)]


def check_doors(design: Design) -> list[Check]:
    out = []
    for code, w, h in design.doors:
        if w > 600 or h > 2400:
            out.append(Check(f"Pintu {code}", Status.WARNING,
                             f"{w:.0f} × {h:.0f} mm; daun selebar ini rawan turun dan melenting", Basis.ESTIMATED))
        elif w < 150:
            out.append(Check(f"Pintu {code}", Status.FAIL, f"Lebar {w:.0f} mm terlalu sempit untuk engsel sendok"))
        else:
            out.append(Check(f"Pintu {code}", Status.PASS, f"{w:.0f} × {h:.0f} mm"))
    return out


def check_materials(design: Design) -> list[Check]:
    unmeasured = sorted({c.material.name for c in design.components if not c.material.measured_thickness})
    if unmeasured:
        return [Check("Tebal material", Status.WARNING, "Belum diukur, memakai tebal nominal: " + ", ".join(unmeasured))]
    return [Check("Tebal material", Status.PASS, "Semua material memakai tebal terukur")]


def validate(design: Design, trim: float = 10) -> list[Check]:
    checks = [*check_fits_stock(design, trim), *check_collisions(design), *check_sag(design),
              *check_tipping(design), *check_doors(design), *check_materials(design)]
    checks += [Check(n, Status.FAIL, msg) for n, msg in design.template_failures]
    checks.append(Check("Kekuatan sambungan", Status.NOT_VERIFIED,
                        "Jumlah sekrup memakai aturan praktis, bukan hitungan kekuatan"))
    return checks


def overall(checks: list[Check]) -> Status:
    for s in (Status.FAIL, Status.NOT_VERIFIED, Status.WARNING):
        if any(c.status is s for c in checks):
            return s
    return Status.PASS
