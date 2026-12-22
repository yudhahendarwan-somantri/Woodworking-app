"""Workbook Excel. Subtotal dan total memakai formula, sehingga harga bisa diisi langsung di Excel."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .common import QUALITY_TEXT, STATUS_TEXT, WORKFLOW, edges

HEAD = PatternFill("solid", fgColor="2F3E46")
INPUT = PatternFill("solid", fgColor="FFF4CC")
MONEY = '"Rp" #,##0'


def _sheet(wb, name, headers, rows, widths):
    ws = wb.create_sheet(name)
    ws.append(headers)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws


def render(r, title: str, project_id: str, status: str) -> bytes:
    d = r.design
    wb = Workbook()
    wb.remove(wb.active)

    ws = _sheet(wb, "Ringkasan", ["Ringkasan", ""], [
        ["Proyek dan revisi", title], ["ID proyek", project_id], ["Status", status],
        ["Lebar (mm)", d.width], ["Tinggi (mm)", d.height], ["Kedalaman (mm)", d.depth],
        ["Jumlah potongan", sum(c.quantity for c in d.components)], ["Total RAB (Rp)", "=RAB!B9"],
        ["Harga yang belum diisi", "=RAB!B10"], [], ["Pemeriksaan teknik", ""],
        *[[c.name, f"{STATUS_TEXT[c.status]}: {c.message}"] for c in r.checks]], [34, 100])
    ws["B9"].number_format = MONEY
    for row in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        row[0].alignment = Alignment(horizontal="left", wrap_text=True, vertical="top")

    _sheet(wb, "BOM", ["Kategori", "Item", "Jumlah", "Satuan", "Dasar hitungan", "Asal (komponen/operasi)"],
           [[ln.bom.category, ln.bom.name, float(ln.bom.quantity), ln.bom.unit,
             "Dihitung" if ln.bom.basis == "calculated" else "Perkiraan (aturan praktis)", ", ".join(ln.bom.sources)]
            for ln in r.cost.lines], [14, 52, 10, 10, 26, 60])

    # Finishing dibeli per kaleng, bukan per m², jadi baris luasnya tidak punya harga satuan otomatis.
    rows = []
    for i, ln in enumerate(r.cost.lines, 2):
        p = ln.price
        rows.append([ln.bom.category, ln.bom.name, float(ln.bom.quantity), ln.bom.unit, p.pack_size if p else 1,
                     f"=ROUNDUP(C{i}/E{i},0)", int(p.amount) if p else None, f'=IF(G{i}="","",F{i}*G{i})',
                     p.source if p else None, p.day if p else None,
                     {"verified": "Terverifikasi", "estimated": "Perkiraan"}[p.basis] if p else None, "Belum dibeli"])
    ws = _sheet(wb, "Belanja", ["Kategori", "Item", "Kebutuhan", "Satuan", "Isi per kemasan", "Jumlah beli",
                                "Harga per kemasan (Rp)", "Subtotal (Rp)", "Toko / sumber harga", "Tanggal harga",
                                "Status harga", "Status beli"], rows, [14, 52, 11, 9, 11, 10, 16, 16, 26, 14, 14, 14])
    last = len(rows) + 1
    for i in range(2, last + 1):
        ws[f"G{i}"].number_format = ws[f"H{i}"].number_format = MONEY
        ws[f"J{i}"].number_format = "yyyy-mm-dd"
        for col in "EGIJKL":
            ws[f"{col}{i}"].fill = INPUT

    _sheet(wb, "Cutting List", ["Kode", "Komponen", "Jumlah", "Material", "Panjang potong (mm)", "Lebar potong (mm)",
                                "Tebal (mm)", "Panjang jadi (mm)", "Lebar jadi (mm)", "Boleh diputar", "Edge banding"],
           [[c.code, c.name, c.quantity, c.material.name, c.cut_length, c.cut_width, c.thickness, c.length, c.width,
             "Tidak, ikuti serat" if c.grain_locked else "Ya", edges(c)] for c in d.components],
           [8, 34, 8, 40, 12, 12, 8, 12, 12, 18, 16])

    names = {c.material.key: c.material.name for c in d.components}
    rows = []
    for key, ly in r.plan.sheets.items():
        for no, sh in enumerate(ly.sheets, 1):
            rows += [[names[key], no, p.code, p.x, p.y, p.length, p.width, "Ya" if p.rotated else "Tidak",
                      QUALITY_TEXT[ly.quality]] for p in sh.placements]
    for key, bl in r.plan.bars.items():
        for no, bar in enumerate(bl.bars, 1):
            x = 0.0
            for code, ln in bar:
                rows.append([names[key], no, code, x, 0, ln, None, "Tidak", QUALITY_TEXT[bl.quality]])
                x += ln + bl.kerf
    _sheet(wb, "Optimasi Lembar", ["Material", "Lembar/batang ke", "Kode", "X dari sudut (mm)", "Y dari sudut (mm)",
                                   "Ukuran X (mm)", "Ukuran Y (mm)", "Diputar", "Mutu hasil"], rows,
           [40, 12, 8, 12, 12, 12, 12, 10, 34])

    _sheet(wb, "Hardware", ["Item", "Jumlah", "Satuan", "Dipakai di"],
           [[h.name, h.quantity, h.unit, h.source] for h in d.hardware], [40, 10, 10, 44])
    band = [c for c in d.components if c.banding_mm]
    ws = _sheet(wb, "Edge Banding", ["Kode", "Komponen", "Jumlah", "Sisi", "Tebal banding (mm)", "Total (m)"],
                [[c.code, c.name, c.quantity, edges(c), c.banding_thickness, round(c.banding_mm / 1000, 2)]
                 for c in band], [8, 34, 8, 16, 14, 12])
    if band:
        ws.append(["", "Total tanpa cadangan", "", "", "", f"=SUM(F2:F{len(band) + 1})"])

    o = r.cost.other
    ws = _sheet(wb, "RAB", ["Biaya", "Jumlah (Rp)"], [
        ["Material, hardware, finishing", f"=SUM(Belanja!H2:H{last})"], ["Upah", int(o.labor)],
        ["Transportasi", int(o.transport)], ["Jasa potong", int(o.cutting_service)],
        ["Pemasangan", int(o.installation)], ["Cadangan (%)", float(o.contingency_percent)],
        ["Cadangan (Rp)", "=ROUND(SUM(B2:B6)*B7/100,0)"], ["Total", "=SUM(B2:B6)+B8"],
        ["Item yang belum ada harganya", f"=COUNTBLANK(Belanja!G2:G{last})"], [],
        ["Sisa potongan sudah termasuk di jumlah lembar, jadi tidak ditambah lagi sebagai waste."]], [64, 20])
    for i in (2, 3, 4, 5, 6, 8, 9):
        ws[f"B{i}"].number_format = MONEY
    for i in (3, 4, 5, 6, 7):
        ws[f"B{i}"].fill = INPUT
    ws["A9"].font = ws["B9"].font = Font(bold=True)

    _sheet(wb, "Alur Kerja", ["No", "Tahap", "Selesai", "Perkiraan (jam)", "Aktual (jam)", "Catatan"],
           [[i, w, "", None, None, ""] for i, w in enumerate(WORKFLOW, 1)], [6, 40, 10, 14, 14, 40])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
