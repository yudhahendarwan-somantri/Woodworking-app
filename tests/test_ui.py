"""Alur utama lewat browser: proyek baru, perbaiki desain, simpan, isi harga, revisi, setujui, unduh."""
import os
import socket
import threading
import time

import pytest
import uvicorn

from woodcraft.api import WEB, create_app

sync_api = pytest.importorskip("playwright.sync_api")
if not WEB.is_dir():
    pytest.skip("tampilan web belum di-build", allow_module_level=True)

SHOTS = os.environ.get("WOODCRAFT_SHOTS")


@pytest.fixture
def url(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(tmp_path / "ui.db"), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run)
    t.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join()


@pytest.fixture
def page(url):
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(executable_path=os.environ.get("WOODCRAFT_CHROME"),
                                         args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        except sync_api.Error as e:
            pytest.skip(f"Chromium tidak tersedia: {e}")
        p = browser.new_page(viewport={"width": 1440, "height": 900})
        p.set_default_timeout(15000)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        # 422 saat mengetik nilai antara adalah jawaban yang diharapkan, bukan kerusakan.
        p.on("console", lambda m: m.type == "error" and "status of 422" not in m.text and errors.append(m.text))
        p.goto(url)
        yield p
        browser.close()
        assert errors == []


def shot(page, name):
    if SHOTS:
        page.wait_for_timeout(500)
        page.screenshot(path=f"{SHOTS}/{name}.png")


def test_from_idea_to_documents(page):
    page.get_by_role("link", name="Material dan harga").click()
    page.get_by_role("button", name="Tambah ukuran umum").click()
    page.get_by_role("cell", name="Multipleks 18 mm", exact=True).wait_for()
    shot(page, "1-material")

    page.get_by_role("link", name="Proyek").click()
    page.get_by_role("button", name="Proyek baru").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Nama").fill("Lemari sepatu")
    for label, v in (("Lebar", "1200"), ("Tinggi", "1800"), ("Kedalaman", "350")):
        dialog.get_by_label(label, exact=True).fill(v)
    dialog.get_by_role("button", name="Buat proyek").click()

    side = page.get_by_role("complementary", name="Pemeriksaan")
    side.get_by_text("wajib diikat ke dinding").wait_for()
    page.get_by_label("Beban rencana rak").fill("15")
    side.get_by_text("batas 1,9 mm").wait_for()  # rak 1164 mm gagal
    page.get_by_role("button", name="Simpan sebagai R1").click()
    page.get_by_role("tab", name="Persetujuan dan revisi").click()
    page.get_by_text("Belum bisa disetujui").wait_for()
    assert page.get_by_role("button", name="Setujui R1").count() == 0

    page.get_by_role("tab", name="Desain").click()
    page.get_by_label("Pintu").select_option("1")
    page.get_by_label("Jumlah rak").fill("5")
    page.get_by_role("button", name="Tambah kompartemen").click()
    page.get_by_label("Ikat ke dinding").check()
    page.get_by_label("Tebal edge banding").fill("0,5")
    page.get_by_label("Tinggi plint").fill("80")
    side.get_by_text("Gagal").first.wait_for(state="detached")
    page.get_by_role("button", name="P005", exact=True).click()
    side.get_by_role("heading", name="P005").wait_for()
    shot(page, "2-desain")
    page.get_by_label("Sembunyikan pintu").check()
    shot(page, "3-desain-tanpa-pintu")
    page.get_by_role("button", name="Simpan sebagai R2").click()
    page.get_by_role("button", name="Simpan sebagai R3").wait_for()

    page.get_by_role("tab", name="Pola potong").click()
    page.get_by_role("heading", name="Multipleks 18 mm: 2 lembar").wait_for()
    shot(page, "4-potong")

    page.get_by_role("tab", name="BOM").click()
    page.get_by_role("row", name="Multipleks 18 mm Material").get_by_role("button").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Harga per kemasan").fill("1000")
    dialog.get_by_label("Toko atau sumber").fill("harga uji")
    dialog.get_by_role("button", name="Simpan harga").click()
    page.get_by_role("cell", name="Rp 2.000").wait_for()
    shot(page, "5-bom")

    page.get_by_role("tab", name="Persetujuan dan revisi").click()
    button = page.get_by_role("button", name="Setujui R2")
    assert button.is_disabled()
    for box in page.get_by_role("tabpanel").get_by_role("checkbox").all():
        box.check()
    shot(page, "6-persetujuan")
    button.click()
    with page.expect_download() as d:
        page.get_by_role("link", name="Unduh PDF").click()
    assert d.value.suggested_filename == "lemari-sepatu-R2.pdf"
    with open(d.value.path(), "rb") as f:
        assert f.read(4) == b"%PDF"
    shot(page, "7-dokumen")

    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("tab", name="Desain").click()
    shot(page, "8-hp")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("kind, sizes", [("desk", ("1200", "750", "600")), ("tv_wall", ("2400", "2400", "350"))])
def test_other_furniture_can_be_saved(page, kind, sizes):
    page.get_by_role("link", name="Material dan harga").click()
    page.get_by_role("button", name="Tambah ukuran umum").click()
    page.get_by_role("cell", name="Multipleks 18 mm", exact=True).wait_for()
    page.get_by_role("link", name="Proyek").click()
    page.get_by_role("button", name="Proyek baru").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Nama").fill(kind)
    dialog.get_by_label("Jenis furnitur").select_option(kind)
    for label, v in zip(("Lebar", "Tinggi", "Kedalaman"), sizes, strict=True):
        dialog.get_by_label(label).fill(v)
    dialog.get_by_role("button", name="Buat proyek").click()
    page.get_by_role("button", name="P001").wait_for()
    shot(page, f"9-{kind}")
    page.get_by_role("button", name="Simpan sebagai R1").click()
    page.get_by_role("tab", name="Pola potong").click()
    page.get_by_role("heading", name="Multipleks 18 mm:").wait_for()


def test_buying_cutting_and_revising(page):
    page.get_by_role("link", name="Material dan harga").click()
    page.get_by_role("button", name="Tambah ukuran umum").click()
    page.get_by_role("cell", name="Multipleks 18 mm", exact=True).wait_for()
    page.get_by_role("link", name="Proyek").click()
    page.get_by_role("button", name="Proyek baru").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Nama").fill("Rak dapur")
    for label, v in (("Lebar", "800"), ("Tinggi", "900"), ("Kedalaman", "400")):
        dialog.get_by_label(label, exact=True).fill(v)
    dialog.get_by_label("Anggaran").fill("1000000")
    dialog.get_by_role("button", name="Buat proyek").click()
    page.get_by_role("button", name="Simpan sebagai R1").click()

    page.get_by_role("tab", name="Belanja").click()
    page.get_by_text("belum disetujui").wait_for()
    page.get_by_role("row", name="Multipleks 18 mm Material").get_by_role("button", name="Catat beli").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Harga per kemasan").fill("250000")
    dialog.get_by_label("Toko").fill("toko uji")
    dialog.get_by_text("Cukup untuk R1").wait_for()
    dialog.get_by_role("button", name="Simpan pembelian").click()
    page.get_by_role("heading", name="Sudah cukup").wait_for()
    page.get_by_role("button", name="Catat biaya lain").click()
    dialog.get_by_label("Jumlah").fill("50000")
    dialog.get_by_label("Keterangan").fill("ongkos kirim")
    dialog.get_by_role("button", name="Simpan biaya").click()
    page.get_by_text("Anggaran tersisa Rp 700.000").wait_for()
    shot(page, "10-belanja")

    page.get_by_role("tab", name="Pengerjaan").click()
    assert page.get_by_role("button", name="Sudah dipotong").first.is_disabled()
    page.get_by_role("tab", name="Persetujuan dan revisi").click()
    for box in page.get_by_role("tabpanel").get_by_role("checkbox").all():
        box.check()
    page.get_by_role("button", name="Setujui R1").click()
    page.get_by_role("link", name="Unduh PDF").wait_for()

    page.get_by_role("tab", name="Pengerjaan").click()
    page.get_by_role("button", name="Sudah dipotong").first.click()
    page.get_by_role("heading", name="1 dari 1 lembar dipotong").first.wait_for()
    page.get_by_label("Selesai: Belanja material").click()
    page.get_by_role("heading", name="Tahapan: 1 dari 13 selesai").wait_for()
    page.get_by_role("button", name="Turunkan Persiapan proyek").click()
    page.get_by_role("listitem").first.get_by_text("Belanja material").wait_for()
    shot(page, "11-pengerjaan")

    page.get_by_role("tab", name="Desain").click()
    page.get_by_role("complementary", name="Parameter desain").get_by_label("Tinggi", exact=True).fill("1000")
    page.get_by_role("button", name="Simpan sebagai R2").click()
    page.get_by_role("button", name="Simpan sebagai R3").wait_for()
    page.get_by_role("tab", name="Pengerjaan").click()
    page.get_by_role("heading", name="Panel dari revisi sebelumnya").wait_for()
    page.get_by_text("Panel samping, 900 × 394 mm").first.wait_for()
    shot(page, "12-revisi")
    page.set_viewport_size({"width": 390, "height": 844})
    shot(page, "13-hp")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
