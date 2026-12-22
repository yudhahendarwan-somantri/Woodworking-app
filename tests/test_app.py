import io
import sqlite3

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from woodcraft.api import create_app

BAY = {"kind": "shelves", "shelves": 3, "doors": 1}
PARAMS = {"template": "cabinet", "width": 1200, "height": 1800, "depth": 350, "bays": [BAY, BAY],
          "shelf_load_kg_per_m": 15, "wall_anchor": True}


@pytest.fixture
def app(tmp_path):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        c.db = tmp_path / "t.db"
        ids = {}
        for role, t in (("carcass", 18), ("back", 6), ("front", 15)):
            r = c.post("/api/materials", json={"name": f"Uji {t}", "category": "plywood", "nominal_thickness": t,
                                               "e_modulus": 5500})
            ids[role] = r.json()["id"]
        c.roles = ids
        c.project = c.post("/api/projects", json={"name": "Lemari Uji"}).json()["id"]
        yield c


def make(c, status=201, **changes):
    r = c.post(f"/api/projects/{c.project}/versions", json={"params": PARAMS | changes, "materials": c.roles})
    assert r.status_code == status, r.text
    return r.json()


def approve(c, v):
    ack = [k["name"] for k in v["checks"] if k["status"] in ("WARNING", "NOT_VERIFIED")]
    return c.post(f"/api/versions/{v['id']}/approve", json={"acknowledged": ack})


def test_revision_keeps_the_old_version(app):
    r1 = make(app)
    r2 = make(app, height=2000)
    assert (r1["number"], r2["number"]) == (1, 2)
    again = app.get(f"/api/versions/{r1['id']}").json()
    assert again["components"] == r1["components"] and again["cutting"] == r1["cutting"]
    diff = app.get(f"/api/versions/{r1['id']}/compare/{r2['id']}").json()
    assert diff["params"]["height"] == {"before": 1800, "after": 2000}
    assert diff["components"]["Panel samping"]["after"]["cut_length"] == 2000
    assert diff["assembly_affected"]


def test_material_and_price_edits_do_not_touch_old_versions(app):
    v = make(app)
    key = f"material:{app.roles['carcass']}"
    app.put(f"/api/materials/{app.roles['carcass']}", json={"name": "Uji 18", "category": "plywood",
            "nominal_thickness": 18, "measured_thickness": 17, "e_modulus": 5500})
    app.post("/api/prices", json={"item_key": key, "amount": 100, "source": "uji", "day": "2026-01-01",
                                  "basis": "estimated"})
    assert app.get(f"/api/versions/{v['id']}").json() == v
    new = make(app)
    assert new["components"][0]["thickness"] == 17
    assert next(b for b in new["bom"] if b["item_key"] == key)["price"]["amount"] == 100
    assert approve(app, v).status_code == 200  # tetap memakai material lama


def test_failed_design_stays_concept(app):
    v = make(app, wall_anchor=False)
    assert v["status"] == "CONCEPT"
    r = approve(app, v)
    assert r.status_code == 409 and "Risiko terguling" in r.json()["detail"]


def test_approval_requires_reading_warnings_then_freezes(app):
    v = make(app)
    r = app.post(f"/api/versions/{v['id']}/approve", json={})
    assert r.status_code == 409 and "Risiko terguling" in r.json()["detail"]
    assert app.get(f"/api/versions/{v['id']}/documents/pdf").status_code == 404
    assert approve(app, v).json()["status"] == "PRODUCTION_READY"
    assert approve(app, v).status_code == 409
    first = app.get(f"/api/versions/{v['id']}/documents/pdf").content
    make(app, height=1900)
    assert app.get(f"/api/versions/{v['id']}/documents/pdf").content == first
    raw = sqlite3.connect(app.db)
    for sql in ("UPDATE components SET cut_length = 1", "DELETE FROM documents", "UPDATE bom_items SET quantity = '9'",
                "DELETE FROM cutting_placements", "UPDATE design_versions SET params = '{}' WHERE number = 1"):
        with pytest.raises(sqlite3.IntegrityError, match="disetujui"):
            raw.execute(sql)
    raw.close()


def test_bad_input_is_rejected_and_leaves_nothing_behind(app):
    assert "tidak muat" in make(app, 422, width=3000)["detail"]
    make(app, 422, width=-5)
    make(app, 422, bukan_parameter=1)
    assert make(app)["number"] == 1
    r = app.post("/api/materials", json={"name": "Salah", "category": "x", "nominal_thickness": 18,
                                         "measured_thickness": 9})
    assert r.status_code == 422


def test_foreign_host_is_refused(app):
    assert app.get("/api/projects", headers={"host": "evil.example"}).status_code == 400


def test_documents_match_the_version(app):
    v = make(app)
    approve(app, v)
    wb = load_workbook(io.BytesIO(app.get(f"/api/versions/{v['id']}/documents/xlsx").content))
    rows = list(wb["Cutting List"].iter_rows(min_row=2, values_only=True))
    assert [(r[0], r[2], r[4], r[5]) for r in rows] == [
        (c["code"], c["quantity"], c["cut_length"], c["cut_width"]) for c in v["components"]]
    assert wb["RAB"]["B9"].value == "=SUM(B2:B6)+B8"
    assert app.get(f"/api/versions/{v['id']}/documents/pdf").content.startswith(b"%PDF")


def test_preview_matches_saved_version(app):
    r = app.post("/api/preview", json={"params": PARAMS, "materials": app.roles}).json()
    v = make(app)
    pick = ("code", "quantity", "cut_length", "cut_width", "boxes")
    assert [{k: c[k] for k in pick} for c in r["components"]] == [{k: c[k] for k in pick} for c in v["components"]]
    assert [c["status"] for c in r["checks"]] == [c["status"] for c in v["checks"]]


def test_reprice_updates_drafts_only(app):
    v = make(app)
    key = f"material:{app.roles['carcass']}"
    n = int(next(b for b in v["bom"] if b["item_key"] == key)["quantity"])
    price = {"item_key": key, "amount": 1000, "source": "uji", "day": "2026-01-01", "basis": "estimated"}
    app.post("/api/prices", json=price)
    v = app.post(f"/api/versions/{v['id']}/reprice").json()
    assert v["cost"]["goods"] == v["cost"]["total"] == 1000 * n
    assert approve(app, v).status_code == 200
    app.post("/api/prices", json=price | {"amount": 9999, "day": "2026-02-01"})
    assert app.post(f"/api/versions/{v['id']}/reprice").status_code == 409
    assert app.get(f"/api/versions/{v['id']}").json()["cost"]["total"] == 1000 * n


def test_writes_from_other_sites_are_refused(app):
    r = app.post("/api/materials/starter", headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    assert app.post("/api/materials/starter", headers={"origin": "http://testserver"}).json()["added"] == 9
    assert app.post("/api/materials/starter").json()["added"] == 0
