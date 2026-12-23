import shutil
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from test_app import BAY, app, approve, make  # noqa: F401

from woodcraft.api import create_app
from woodcraft.engine.execution import Need, Piece, reuse

OLD = Path(__file__).parent / "data" / "v0.1.0.db"


def state(c, v):
    r = c.get(f"/api/versions/{v['id']}/execution")
    assert r.status_code == 200, r.text
    return r.json()


def key(c, role="carcass"):
    return c.roles[role]


def line(st, item):
    return next(x for x in st["shopping"] if x["item_key"] == item)


def buy(c, v, item, packs, **kw):
    r = c.post(f"/api/versions/{v['id']}/purchases", json={
        "item_key": item, "packs": packs, "pack_price": 1000, "source": "uji", "day": "2026-01-01"} | kw)
    assert r.status_code == 201, r.text
    return r.json()


def cut(c, v, no, role="carcass"):
    return c.post(f"/api/versions/{v['id']}/cuts", json={"material_key": key(c, role), "sheet_no": no})


# --- Pencocokan panel ------------------------------------------------------------------------------

def test_reuse_rules():
    locked = Need("m", "A", "Rak", 500, 300, 2, True)
    free = Need("m", "B", "Laci", 300, 500, 1, False)
    along, across = Piece("m", "x", "Rak", 500, 300), Piece("m", "y", "Laci", 500, 300, cross_grain=True)
    reused, left, unused = reuse([free, locked], [across, along, Piece("m", "z", "Rak", 501, 300),
                                                 Piece("lain", "q", "Rak", 500, 300)])
    assert left == {"A": 1, "B": 0}  # terkunci serat hanya menerima yang searah; sisanya dipakai laci
    assert {(n.code, q) for n, q in reused} == {("A", 1), ("B", 1)}
    assert {p.code for p in unused} == {"z", "q"}


# --- Migrasi ---------------------------------------------------------------------------------------

def test_upgrade_keeps_existing_data_and_makes_a_backup(tmp_path):
    db = tmp_path / "woodcraft.db"
    shutil.copy(OLD, db)
    raw = sqlite3.connect(OLD)
    before = {t: raw.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in
              ("materials", "projects", "design_versions", "components", "cutting_placements", "documents")}
    raw.close()
    for _ in range(2):  # pembukaan kedua tidak boleh membuat cadangan lagi
        with TestClient(create_app(db)) as c:
            p = c.get("/api/projects").json()[0]
            assert (p["name"], p["tasks_total"], p["tasks_done"]) == ("Lemari lama", 13, 0)
            v = p["versions"][0]
            assert v["status"] == "PRODUCTION_READY"
            assert state(c, v)["plan"][0]["sheets"]
            assert c.get(f"/api/versions/{v['id']}/documents/pdf").content.startswith(b"%PDF")
    raw = sqlite3.connect(db)
    for t, rows in before.items():
        assert raw.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() == rows
    raw.close()
    backups = list(tmp_path.glob("woodcraft-cadangan-*.db"))
    assert len(backups) == 1
    raw = sqlite3.connect(backups[0])
    assert raw.execute("SELECT version_num FROM alembic_version").fetchone() == ("0001",)
    raw.close()


# --- Belanja ---------------------------------------------------------------------------------------

def test_shopping_counts_down_and_uses_pack_size(app):  # noqa: F811
    v = make(app)
    screw = "hardware:screw-4x50"
    need = int(line(state(app, v), screw)["need"])
    p = buy(app, v, screw, 1, pack_size=20, pack_price=5000)
    after = line(state(app, v), screw)
    assert (int(after["bought"]), int(after["missing"])) == (20, need - 20)
    prices = app.get("/api/prices", params={"item_key": screw}).json()
    assert (prices[0]["amount"], prices[0]["pack_size"], prices[0]["basis"]) == (5000, 20, "verified")
    app.delete(f"/api/purchases/{p['id']}")
    assert int(line(state(app, v), screw)["missing"]) == need
    r = app.post(f"/api/versions/{v['id']}/purchases", json={"item_key": "hardware:ngawur", "packs": 1,
                 "pack_price": 1, "source": "x", "day": "2026-01-01"})
    assert r.status_code == 409


def test_items_dropped_by_a_revision_become_surplus(app):  # noqa: F811
    v1 = make(app)
    buy(app, v1, "hardware:hinge-overlay", 8)
    v2 = make(app, bays=[BAY | {"doors": 0}] * 2)
    x = line(state(app, v2), "hardware:hinge-overlay")
    assert (x["need"], x["missing"], x["extra"]) == ("0", "0", "8")


# --- Pemotongan ------------------------------------------------------------------------------------

def test_cut_needs_approval_and_can_be_undone(app):  # noqa: F811
    v = make(app)
    assert cut(app, v, 1).status_code == 409
    approve(app, v)
    item = f"material:{key(app)}"
    need = line(state(app, v), item)["need"]
    assert cut(app, v, 1).status_code == 204
    assert cut(app, v, 1).status_code == 409
    assert cut(app, v, 99).status_code == 409
    st = state(app, v)
    sheet = next(j for j in st["plan"] if j["material_key"] == key(app))["sheets"][0]
    assert sheet["cut_id"] and sheet["cut_at"].endswith("+00:00")
    assert line(st, item)["need"] == need
    assert app.delete(f"/api/cuts/{sheet['cut_id']}").status_code == 204
    assert cut(app, v, 1).status_code == 204


def pieces_needed(v, role_key):
    return sorted((c["code"], c["quantity"]) for c in v["components"] if c["material_key"] == role_key)


def test_revision_reuses_cut_panels_and_replans_the_rest(app):  # noqa: F811
    v1 = make(app)
    approve(app, v1)
    sheets = next(j for j in state(app, v1)["plan"] if j["material_key"] == key(app))["sheets"]
    n = len(sheets)
    for s in sheets:
        assert cut(app, v1, s["sheet_no"]).status_code == 204
    buy(app, v1, f"material:{key(app)}", n)

    # Tinggi berubah: panel samping dan sekat harus dipotong lagi, atas, bawah, dan rak tetap terpakai.
    v2 = make(app, height=1900)
    st = state(app, v2)
    reused = {r["name"]: r["quantity"] for r in st["reused"]}
    assert reused == {"Panel atas": 1, "Panel bawah": 1, "Rak kompartemen 1": 3, "Rak kompartemen 2": 3}
    assert sorted(u["name"] for u in st["unused"]) == ["Panel samping", "Panel samping", "Sekat tegak"]
    assert "belum disetujui" in st["cut_blocked"]

    plan = next(j for j in st["plan"] if j["material_key"] == key(app))
    placed = sorted(p["code"] for s in plan["sheets"] for p in s["placements"])
    codes = {c["name"]: c["code"] for c in v2["components"]}
    assert placed == sorted([codes["Panel samping"]] * 2 + [codes["Sekat tegak"]])
    x = line(st, f"material:{key(app)}")
    assert (int(x["need"]), int(x["missing"])) == (n + len(plan["sheets"]), len(plan["sheets"]))

    # Setelah R2 dipotong, polanya beku dan catatan R1 tidak bisa dibatalkan lagi.
    approve(app, v2)
    assert "R2 sudah disetujui" in state(app, v1)["cut_blocked"]
    assert cut(app, v2, 1).status_code == 204
    again = next(j for j in state(app, v2)["plan"] if j["material_key"] == key(app))
    assert [s["placements"] for s in again["sheets"]] == [s["placements"] for s in plan["sheets"]]
    old = next(j for j in state(app, v1)["plan"] if j["material_key"] == key(app))["sheets"][0]["cut_id"]
    assert app.delete(f"/api/cuts/{old}").status_code == 409


def test_same_design_after_full_cut_needs_no_more_sheets(app):  # noqa: F811
    v1 = make(app)
    approve(app, v1)
    for j in state(app, v1)["plan"]:
        for s in j["sheets"]:
            app.post(f"/api/versions/{v1['id']}/cuts", json={"material_key": j["material_key"], "sheet_no": s["sheet_no"]})
    st = state(app, make(app))
    assert st["plan"] == [] and st["unused"] == []
    assert all(x["missing"] == "0" for x in st["shopping"] if x["category"] == "Material")


# --- Biaya dan tahapan -----------------------------------------------------------------------------

def test_actual_cost_adds_purchases_and_expenses(app):  # noqa: F811
    v = make(app)
    buy(app, v, f"material:{key(app)}", 3, pack_price=2000)
    for cat, amount in (("transport", 500), ("other", 70)):
        app.post(f"/api/projects/{app.project}/expenses", json={"category": cat, "amount": amount, "day": "2026-01-02"})
    cost = state(app, v)["cost"]
    rows = {r["name"]: r["actual"] for r in cost["rows"]}
    assert rows["Material"] == 6000 and rows["Transportasi"] == 500 and cost["actual"] == 6570
    assert not cost["complete"]


def test_tasks_can_be_changed_and_reordered(app):  # noqa: F811
    v = make(app)
    tasks = state(app, v)["tasks"]
    assert len(tasks) == 13
    t = tasks[1]
    body = {"name": "Belanja di toko", "done": True, "actual_hours": 2.5, "note": "ramai"}
    done = app.put(f"/api/tasks/{t['id']}", json=body).json()
    assert done["done_at"] and app.put(f"/api/tasks/{t['id']}", json=body).json()["done_at"] == done["done_at"]
    new = app.post(f"/api/projects/{app.project}/tasks", json={"name": "Foto hasil"}).json()
    ids = [new["id"], *(x["id"] for x in tasks)]
    assert app.put(f"/api/projects/{app.project}/tasks/order", json={"ids": ids}).status_code == 204
    assert app.put(f"/api/projects/{app.project}/tasks/order", json={"ids": ids[1:]}).status_code == 409
    assert state(app, v)["tasks"][0]["name"] == "Foto hasil"
    app.delete(f"/api/tasks/{new['id']}")
    p = app.get("/api/projects").json()[0]
    assert (p["tasks_total"], p["tasks_done"]) == (13, 1)
