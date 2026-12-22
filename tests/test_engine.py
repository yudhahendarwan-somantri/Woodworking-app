import random
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from woodcraft.engine import costing, cutting, templates, validation
from woodcraft.engine.benchmarks import BENCHMARKS, CAB, PLY6, PLY18, WPC, shelf
from woodcraft.engine.costing import OtherCosts, Price, PriceBasis
from woodcraft.engine.cutting import Part, Placement, Quality, Stock
from woodcraft.engine.model import DesignError, Status
from woodcraft.engine.templates import CabinetParams


def cabinet(**kw):
    base = {"width": 1200, "height": 1800, "depth": 350, "bays": [shelf(0)]}
    return CabinetParams(**(base | kw))


def by_role(design, role):
    return next(c for c in design.components if c.role == role)


def status(design, prefix):
    return next(c for c in validation.validate(design) if c.name.startswith(prefix)).status


# --- Dimensi -------------------------------------------------------------------------------------

def test_inner_width_matches_blueprint_example():
    d = templates.build(cabinet(), CAB)
    top = by_role(d, "top")
    assert (top.length, top.width, by_role(d, "side").length) == (1164, 344, 1800)


def test_top_over_sides_changes_the_formula():
    d = templates.build(cabinet(construction="top_over_sides"), CAB)
    assert by_role(d, "top").length == 1200
    assert by_role(d, "side").length == 1782


def test_measured_thickness_drives_geometry():
    thin = replace(PLY18, measured_thickness=17.2)
    d = templates.build(cabinet(), CAB | {"carcass": thin})
    assert by_role(d, "top").length == 1165.6


def test_cut_size_excludes_banding():
    d = templates.build(cabinet(bays=[shelf(0, 2)], banding_thickness=1), CAB)
    door = by_role(d, "door")
    assert door.width == 598.5  # (1200 - celah 3) / 2
    assert (door.cut_length, door.cut_width) == (1798, 596.5)


def test_uneven_bays_and_rejected_overflow():
    d = templates.build(cabinet(bays=[shelf(1) | {"width": 400}, shelf(1)]), CAB)
    assert sorted(c.length for c in d.components if c.role == "shelf") == [400, 746]
    with pytest.raises(DesignError):
        templates.build(cabinet(bays=[shelf(1) | {"width": 1300}, shelf(1)]), CAB)


def test_drawer_box_leaves_slide_clearance():
    d = templates.build(cabinet(height=800, depth=560, bays=[{"kind": "drawers", "drawers": 3}]), CAB)
    assert by_role(d, "drawer_bottom").length == 1164 - 26
    assert by_role(d, "drawer_side").length == 500


def test_shallow_cabinet_cannot_take_slides():
    d = templates.build(cabinet(height=800, depth=250, bays=[{"kind": "drawers", "drawers": 2}]), CAB)
    assert status(d, "Rel laci") is Status.FAIL


@pytest.mark.parametrize("key", BENCHMARKS)
def test_benchmark_has_no_failures(key):
    _, params, mats = BENCHMARKS[key]
    failed = [c for c in validation.validate(templates.build(params, mats)) if c.status is Status.FAIL]
    assert failed == []


def test_no_collisions_across_random_cabinets():
    rng = random.Random(7)
    built = 0
    for _ in range(300):
        bays = [rng.choice([shelf(rng.randint(0, 6), rng.randint(0, 2)), {"kind": "drawers", "drawers": rng.randint(1, 4)}])
                for _ in range(rng.randint(1, 4))]
        p = cabinet(width=rng.randint(500, 2400), height=rng.randint(500, 2400), depth=rng.randint(280, 700),
                    bays=bays, plinth_height=rng.choice([0, 80]), adjustable_shelves=rng.random() < 0.5,
                    construction=rng.choice(["top_between_sides", "top_over_sides"]),
                    banding_thickness=rng.choice([0, 0.5, 2]))
        try:
            d = templates.build(p, CAB)
        except DesignError:
            continue
        built += 1
        assert all(c.status is Status.PASS for c in validation.check_collisions(d)), p
    assert built > 200


def test_collision_is_detected():
    d = templates.build(cabinet(), CAB)
    box = by_role(d, "bottom").boxes[0]
    by_role(d, "bottom").boxes[0] = replace(box, x=box.x - 5)
    assert status(d, "Komponen saling") is Status.FAIL


# --- Validasi teknik -----------------------------------------------------------------------------

def test_sag_matches_hand_calculation():
    # 1,5 * 5wL^4/384EI; w = 52,1*9,80665/1000; I = 300*18^3/12; E = 7465 -> 16,83 mm
    from woodcraft.engine.model import Span
    s = Span("X", 1164, 300, 52.1, replace(PLY18, e_modulus=7465))
    assert validation.sag(s) == pytest.approx(16.83, abs=0.01)


def test_undivided_bookcase_fails_and_divider_fixes_it():
    one = templates.build(cabinet(bays=[shelf(5)], shelf_load_kg_per_m=30), CAB)
    two = templates.build(cabinet(bays=[shelf(5), shelf(5)], shelf_load_kg_per_m=30), CAB)
    assert status(one, "Lendutan") is Status.FAIL
    assert status(two, "Lendutan") is Status.PASS


def test_unknown_inputs_are_never_reported_as_pass():
    assert status(templates.build(cabinet(bays=[shelf(2)]), CAB), "Lendutan") is Status.NOT_VERIFIED
    mats = CAB | {"carcass": replace(PLY18, e_modulus=None)}
    d = templates.build(cabinet(bays=[shelf(2)], shelf_load_kg_per_m=10), mats)
    assert status(d, "Lendutan") is Status.NOT_VERIFIED


def test_tall_cabinet_needs_anchor():
    assert status(templates.build(cabinet(), CAB), "Risiko") is Status.FAIL
    assert status(templates.build(cabinet(wall_anchor=True), CAB), "Risiko") is Status.WARNING


def test_panel_larger_than_sheet_fails():
    assert status(templates.build(cabinet(width=2600), CAB), "Ukuran terhadap") is Status.FAIL


# --- Cutting: hasil referensi yang diketahui ------------------------------------------------------

@pytest.mark.parametrize("parts, stock, sheets", [
    # 8 buah 610 × 610 pas menutup satu lembar bila kerf nol.
    ([Part("A", 610, 610, 8)], Stock(2440, 1220, 0, 0), 1),
    # Kerf 3 mm: 2 × 610 + 3 > 1220, jadi satu baris berisi 3 buah, 3 lembar.
    ([Part("A", 610, 610, 8)], Stock(2440, 1220, 3, 0), 3),
    # Tepat habis dengan kerf: 2 × 608,5 + 3 = 1220 dan 4 × 607,75 -> 607,7 mm.
    ([Part("A", 607.7, 608.5, 8)], Stock(2440, 1220, 3, 0), 1),
    # Serat terkunci: 1200 × 600 hanya bisa 2 × 2 per lembar.
    ([Part("A", 1200, 600, 8)], Stock(2440, 1220, 3, 5), 2),
    # Terkunci melawan panjang lembar: 1300 pada sisi 1220 mustahil dua lajur, satu baris 3 buah.
    ([Part("A", 700, 1100, 4)], Stock(2440, 1220, 3, 10), 2),
])
def test_known_sheet_counts(parts, stock, sheets):
    layout = cutting.optimize(parts, stock)
    assert len(layout.sheets) == sheets
    assert layout.quality is Quality.OPTIMAL


def test_grain_lock_blocks_rotation():
    with pytest.raises(cutting.CuttingError):
        cutting.optimize([Part("A", 600, 2000)], Stock())
    layout = cutting.optimize([Part("A", 600, 2000, rotatable=True)], Stock())
    assert layout.sheets[0].placements[0].rotated


def _guillotine_split(rng, w, h, k, n):
    """Pecah satu lembar menjadi n persegi; jawabannya diketahui: tepat satu lembar."""
    rects = [(w, h)]
    while len(rects) < n:
        rects.sort(key=lambda r: -r[0] * r[1])
        a, b = rects.pop(0)
        if a >= b:
            c = rng.randint(int(a * 0.3), int(a * 0.7))
            rects += [(c, b), (a - c - k, b)]
        else:
            c = rng.randint(int(b * 0.3), int(b * 0.7))
            rects += [(a, c), (a, b - c - k)]
    return rects


def test_recovers_most_zero_waste_layouts():
    # Dua lembar tanpa sisa sama sekali: kasus tersulit, jawabannya diketahui karena dibuat dari pembelahan.
    rng = random.Random(3)
    exact = 0
    for _ in range(25):
        parts = []
        for s in range(2):
            parts += [Part(f"S{s}R{i}", w, h) for i, (w, h) in enumerate(_guillotine_split(rng, 2420, 1200, 3, 7))]
        n = len(cutting.optimize(parts, Stock(2440, 1220, 3, 10)).sheets)
        assert n in (2, 3)
        exact += n == 2
    assert exact >= 15


def test_random_layouts_always_verify():
    rng = random.Random(11)
    for _ in range(60):
        parts = [Part(f"P{i}", rng.randint(60, 1150), rng.randint(60, 1150), rng.randint(1, 5), rng.random() < 0.5)
                 for i in range(rng.randint(1, 9))]
        stock = Stock(2440, 1220, rng.choice([0, 2.2, 3, 4]), rng.choice([0, 10]))
        layout = cutting.optimize(parts, stock, restarts=15)
        assert cutting.verify(layout, parts) == []
        assert len(layout.sheets) >= layout.lower_bound
        assert 0 <= layout.scrap_percent <= 100


def test_verifier_catches_bad_layouts():
    parts = [Part("A", 500, 400, 2)]
    good = cutting.optimize(parts, Stock())
    a = good.sheets[0].placements[0]

    def problems(second):
        return " ".join(cutting.verify(replace(good, sheets=[cutting.Sheet([a, second], [], [])]), parts))
    assert "kurang dari kerf" in problems(replace(a, x=a.x + 501))
    assert "keluar dari area pakai" in problems(replace(a, x=2000))
    assert "melawan arah serat" in problems(Placement("A", 1000, 10, 400, 500, True))
    assert "1 dari 2" in " ".join(cutting.verify(replace(good, sheets=[cutting.Sheet([a], [], [])]), parts))


def test_verifier_rejects_pinwheel():
    """Pola kincir tidak bertumpuk, tetapi tidak bisa dipotong lurus."""
    s = Stock(300, 300, 0, 0)
    pl = [Placement("A", 0, 0, 200, 100, False), Placement("B", 200, 0, 100, 200, False),
          Placement("A", 100, 200, 200, 100, False), Placement("B", 0, 100, 100, 200, False)]
    parts = [Part("A", 200, 100, 2), Part("B", 100, 200, 2)]
    layout = cutting.Layout(s, [cutting.Sheet(pl, [], [])], "", Quality.FEASIBLE, 1, 1, 100)
    assert any("tepi ke tepi" in p for p in cutting.verify(layout, parts))


@pytest.mark.parametrize("key", BENCHMARKS)
def test_benchmark_sheet_counts_are_proven_minimal(key):
    _, params, mats = BENCHMARKS[key]
    plan = costing.cutting_plan(templates.build(params, mats))
    assert {k: v.quality for k, v in plan.sheets.items()} == dict.fromkeys(plan.sheets, Quality.OPTIMAL)


def test_bars():
    r = cutting.optimize_bars([("A", 1400, 4), ("B", 1000, 1)], 2900, 3)
    assert len(r.bars) == 3 and r.quality is Quality.OPTIMAL
    # 1450 + 1450 = 2900 pas, tetapi kerf membuatnya tidak muat.
    assert len(cutting.optimize_bars([("A", 1450, 2)], 2900, 3).bars) == 2
    with pytest.raises(cutting.CuttingError):
        cutting.optimize_bars([("A", 3000, 1)], 2900, 3)


# --- BOM dan biaya --------------------------------------------------------------------------------

def test_every_component_reaches_bom_and_cutting_plan():
    for _, params, mats in BENCHMARKS.values():
        d = templates.build(params, mats)
        plan = costing.cutting_plan(d, prove_seconds=0)
        bom = costing.bill_of_materials(d, plan)
        codes = {c.code for c in d.components}
        assert {s for b in bom if b.category == "Material" for s in b.sources} == codes
        placed = sum(len(s.placements) for ly in plan.sheets.values() for s in ly.sheets)
        placed += sum(len(b) for bl in plan.bars.values() for b in bl.bars)
        assert placed == sum(c.quantity for c in d.components)


def test_wpc_is_bought_per_bar():
    _, params, mats = BENCHMARKS["tv-wall"]
    d = templates.build(params, mats)
    bom = {b.key: b for b in costing.bill_of_materials(d, costing.cutting_plan(d, prove_seconds=0))}
    assert (bom[f"material:{WPC.key}"].quantity, bom[f"material:{WPC.key}"].unit) == (10, "batang")


def _bom():
    d = templates.build(cabinet(), {"carcass": PLY18, "back": PLY6})
    return costing.bill_of_materials(d, costing.cutting_plan(d, prove_seconds=0))


def test_missing_price_is_reported_not_guessed():
    r = costing.cost_report(_bom(), {})
    assert r.total == 0 and not r.complete and all(ln.total is None for ln in r.lines)


def test_cost_total_by_hand():
    day = date(2026, 1, 1)
    p = {"material:ply18": Price(Decimal(1000), "uji", day, PriceBasis.ESTIMATED),
         "material:ply6": Price(Decimal(500), "uji", day, PriceBasis.ESTIMATED),
         "hardware:screw-4x50": Price(Decimal(70), "uji", day, PriceBasis.ESTIMATED, pack_size=100)}
    r = costing.cost_report(_bom(), p, OtherCosts(labor=Decimal(300), contingency_percent=Decimal(10)))
    # 1 lembar 18 mm + 1 lembar 6 mm + 1 dus sekrup + upah = 1870; cadangan 187
    assert r.goods == 1570 and r.contingency == 187 and r.total == 2057
