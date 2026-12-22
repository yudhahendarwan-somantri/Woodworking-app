"""PDF paket produksi: gambar tampak, cutting list, pola potong, BOM, perakitan, QC."""
from __future__ import annotations

import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm as MM
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .common import QUALITY_TEXT, STATUS_TEXT, edges, num, qc_items, rp

PAGE = landscape(A4)
MARGIN = 14 * MM
WIDE = PAGE[0] - 2 * MARGIN
INK, GREY, LINE, WOOD, OFF = (colors.HexColor(c) for c in ("#1F2A30", "#6B7780", "#B8C0C5", "#EAD9BF", "#DDEBDD"))
BODY = ParagraphStyle("b", fontName="Helvetica", fontSize=9, leading=12, textColor=INK)
SMALL = ParagraphStyle("s", parent=BODY, fontSize=8, leading=10)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=18, leading=22, spaceAfter=4)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=6, spaceAfter=4)


def _table(head, rows, widths, align=()):
    total = sum(widths)
    data = [[Paragraph(f"<b>{h}</b>", SMALL) for h in head]]
    data += [[Paragraph(str(v), SMALL) if isinstance(v, str) else v for v in r] for r in rows]
    t = Table(data, [WIDE * w / total for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
                           ("LINEBELOW", (0, 0), (-1, 0), 1, INK), ("LINEBELOW", (0, 1), (-1, -1), 0.3, LINE),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                           *[("ALIGN", (c, 0), (c, -1), "RIGHT") for c in align]]))
    return t


class Views(Flowable):
    """Empat tampak berskala sama. Kotak digambar dari yang terjauh ke yang terdekat."""

    def __init__(self, design, height=118 * MM):
        super().__init__()
        self.d, self.width, self.height = design, WIDE, height

    def draw(self):
        d = self.d
        fronts = any(p.group == "front" for p in d.components)
        views = [("Tampak depan" + (" tanpa pintu dan laci" if fronts else ""), d.width, d.height, "front", False)]
        if fronts:
            views.append(("Tampak depan", d.width, d.height, "front", True))
        views += [("Tampak samping kiri", d.depth, d.height, "side", True), ("Tampak atas", d.width, d.depth, "top", True)]
        gap = 17 * MM
        k = min((self.width - gap * len(views)) / sum(v[1] for v in views), (self.height - 20 * MM) / d.height)
        x = gap
        for title, w, h, kind, with_fronts in views:
            self._view(x, 12 * MM, k, title, w, h, kind, with_fronts)
            x += w * k + gap

    def _view(self, x0, y0, k, title, w, h, kind, with_fronts):
        c = self.canv
        items = []
        for p in self.d.components:
            if not with_fronts and p.group in ("front", "drawer"):
                continue
            for b in p.boxes:
                if kind == "front":
                    items.append((-b.y, b.x, b.z, b.dx, b.dz, p))
                elif kind == "side":
                    items.append((-b.x, b.y, b.z, b.dy, b.dz, p))
                else:
                    # Tampak atas: sisi depan furnitur berada di bawah gambar.
                    items.append((b.z + b.dz, b.x, b.y, b.dx, b.dy, p))
        c.setLineWidth(0.4)
        c.setStrokeColor(INK)
        labels = {}
        for _, a, b, da, db, p in sorted(items, key=lambda i: i[0]):
            c.setFillColor(colors.white if p.group == "back" else WOOD)
            c.rect(x0 + a * k, y0 + b * k, da * k, db * k, fill=1)
            labels.setdefault((p.code, a, b), (a + da / 2, b + db / 2, da, db))
        if kind == "front":
            fronted = with_fronts and any(p.group == "front" for p in self.d.components)
            shown = {p.code for p in self.d.components
                     if (p.group == "front" if fronted else p.group not in ("back", "drawer"))}
            for (code, *_), (a, b, da, db) in labels.items():
                if code not in shown:
                    continue
                upright = db > da and da * k < 20
                self._tag(x0 + a * k, y0 + b * k, code, upright)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(x0, y0 - 11 * MM, title)
        c.setStrokeColor(GREY)
        c.setFillColor(GREY)
        c.setFont("Helvetica", 8)
        yb, xl = y0 - 4 * MM, x0 - 4 * MM
        c.line(x0, yb, x0 + w * k, yb)
        c.line(xl, y0, xl, y0 + h * k)
        for px in (x0, x0 + w * k):
            c.line(px, yb - 3, px, yb + 3)
        for py in (y0, y0 + h * k):
            c.line(xl - 3, py, xl + 3, py)
        c.drawCentredString(x0 + w * k / 2, yb - 9, num(w))
        c.saveState()
        c.translate(xl - 3, y0 + h * k / 2)
        c.rotate(90)
        c.drawCentredString(0, 0, num(h))
        c.restoreState()

    def _tag(self, x, y, text, upright):
        c = self.canv
        c.saveState()
        c.translate(x, y)
        if upright:
            c.rotate(90)
        c.setFillColor(colors.white)
        c.rect(-10, -3.6, 20, 7.6, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont("Helvetica", 6.5)
        c.drawCentredString(0, -2.2, text)
        c.restoreState()


class SheetDrawing(Flowable):
    def __init__(self, layout, sheet, locked):
        super().__init__()
        self.ly, self.sheet, self.locked = layout, sheet, locked
        self.k = min(WIDE / layout.stock.length, 118 * MM / layout.stock.width)
        self.width, self.height = WIDE, layout.stock.width * self.k + 4 * MM

    def draw(self):
        c, k, s = self.canv, self.k, self.ly.stock
        c.setLineWidth(0.8)
        c.setStrokeColor(INK)
        c.setFillColor(colors.HexColor("#F2F2F2"))
        c.rect(0, 0, s.length * k, s.width * k, fill=1)
        c.setLineWidth(0.4)
        for x, y, w, h in self.sheet.offcuts:
            c.setFillColor(OFF)
            c.setDash(3, 2)
            c.rect(x * k, y * k, w * k, h * k, fill=1)
            c.setDash()
            self._text(x, y, w, h, ["Sisa", f"{num(w)} × {num(h)}"], GREY)
        for p in self.sheet.placements:
            c.setFillColor(WOOD)
            c.rect(p.x * k, p.y * k, p.length * k, p.width * k, fill=1)
            grain = "serat: arah X" if p.code in self.locked else "bebas serat"
            self._text(p.x, p.y, p.length, p.width, [p.code, f"{num(p.length)} × {num(p.width)}", grain], INK)

    def _text(self, x, y, w, h, lines, color):
        c, k = self.canv, self.k
        upright = h > w and w * k < 60
        across, along = (w * k, h * k) if upright else (h * k, w * k)
        lines = [t for t in lines[: max(1, int((across - 2) // 9))]]
        size = 7.5
        if across < 9 or max(c.stringWidth(t, "Helvetica", size) for t in lines) > along - 2:
            lines, size = lines[:1], min(6.5, max(4, across - 1.5))
        c.saveState()
        c.translate((x + w / 2) * k, (y + h / 2) * k)
        if upright:
            c.rotate(90)
        c.setFillColor(color)
        for i, t in enumerate(lines):
            c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", size)
            c.drawCentredString(0, (len(lines) - 1) * 4.5 - i * 9 - size / 3, t)
        c.restoreState()


def _cut_steps(sheet) -> str:
    parts = []
    for i, c in enumerate(sheet.cuts, 1):
        way = "melintang di X" if c.axis == "x" else "memanjang di Y"
        parts.append(f"<b>{i}</b> {way} {num(c.position)} ({num(c.start)}–{num(c.end)})")
    return " &nbsp;·&nbsp; ".join(parts)


def render(r, title: str, project_id: str, status: str) -> bytes:
    d = r.design
    names = {c.material.key: c.material.name for c in d.components}
    locked = {c.code for c in d.components if c.grain_locked}
    s = [Paragraph(title, H1),
         Paragraph(f"Ukuran luar {num(d.width)} × {num(d.height)} × {num(d.depth)} mm (lebar × tinggi × kedalaman). "
                   f"Status: <b>{status}</b>. Semua ukuran dalam mm.", BODY), Spacer(1, 4 * MM), Views(d), PageBreak()]

    s += [Paragraph("Pemeriksaan teknik", H2),
          _table(["Pemeriksaan", "Hasil", "Keterangan", "Dasar"],
                 [[c.name, STATUS_TEXT[c.status], c.message, "Dihitung" if c.basis == "calculated" else "Memakai asumsi"]
                  for c in r.checks], [22, 14, 60, 14]), PageBreak(),
          Paragraph("Cutting list", H2),
          Paragraph("Potong menurut kolom ukuran potong. Ukuran jadi sudah termasuk edge banding. "
                    "L = sisi panjang, W = sisi lebar.", BODY), Spacer(1, 2 * MM),
          _table(["Kode", "Komponen", "Jml", "Material", "Potong P", "Potong L", "Tebal", "Jadi P", "Jadi L", "Serat",
                  "Edge banding"],
                 [[c.code, c.name, c.quantity, c.material.name, num(c.cut_length), num(c.cut_width), num(c.thickness),
                   num(c.length), num(c.width), "ikut P" if c.grain_locked else "bebas", edges(c)]
                  for c in d.components], [7, 26, 5, 30, 10, 10, 7, 10, 10, 8, 13]), PageBreak()]

    for key, ly in r.plan.sheets.items():
        for no, sh in enumerate(ly.sheets, 1):
            s += [Paragraph(f"Pola potong: {names[key]}, lembar {no} dari {len(ly.sheets)}", H2),
                  Paragraph(f"Lembar {num(ly.stock.length)} × {num(ly.stock.width)}, kerf {num(ly.stock.kerf)}, "
                            f"trim {num(ly.stock.trim)}. Untuk {len(ly.sheets)} lembar: komponen {num(ly.utilization)}% "
                            f"dari area pakai, buangan {num(ly.scrap_percent)}% dari lembar utuh. "
                            f"Hasil: {QUALITY_TEXT[ly.quality]}.", BODY), Spacer(1, 2 * MM),
                  SheetDrawing(ly, sh, locked), Spacer(1, 2 * MM),
                  Paragraph("Urutan potong. X diukur dari kiri, Y dari bawah gambar; angka dalam kurung adalah rentang "
                            "potongan. Mata gergaji berada di sisi luar garis, menjauhi sudut nol.", SMALL),
                  Paragraph(_cut_steps(sh), SMALL), PageBreak()]
    for key, bl in r.plan.bars.items():
        s += [Paragraph(f"Pola potong batang: {names[key]}", H2),
              _table(["Batang", "Potongan", "Sisa"],
                     [[str(i), ", ".join(f"{c} {num(x)}" for c, x in bar), num(bl.leftover(bar))]
                      for i, bar in enumerate(bl.bars, 1)], [10, 80, 14]), PageBreak()]

    s += [Paragraph("BOM dan biaya", H2),
          _table(["Kategori", "Item", "Jumlah", "Satuan", "Dasar", "Subtotal", "Dipakai di"],
                 [[ln.bom.category, ln.bom.name, num(float(ln.bom.quantity)), ln.bom.unit,
                   "Dihitung" if ln.bom.basis == "calculated" else "Perkiraan",
                   rp(ln.total) or "harga belum diisi", ", ".join(ln.bom.sources)] for ln in r.cost.lines],
                 [13, 38, 8, 8, 11, 17, 42]), Spacer(1, 3 * MM)]
    if r.cost.complete:
        s.append(Paragraph(f"<b>Total {rp(r.cost.total)}</b>, termasuk cadangan {rp(r.cost.contingency)}.", BODY))
    else:
        s.append(Paragraph(f"Total belum bisa dihitung: {len(r.cost.missing)} item belum punya harga.", BODY))
    s += [PageBreak(), KeepTogether([Paragraph("Urutan perakitan", H2)] + [
        Paragraph(f"{i}. {t}", BODY) for i, t in enumerate(d.steps, 1)]), Spacer(1, 5 * MM),
        KeepTogether([Paragraph("Checklist pemeriksaan mutu", H2),
                      _table(["Yang diperiksa", "Hasil", "Catatan"], [[q, "", ""] for q in qc_items(d)], [70, 14, 30])])]

    def footer(c, doc):
        c.setFont("Helvetica", 7.5)
        c.setFillColor(GREY)
        c.drawString(MARGIN, 8 * MM, f"{title}  |  proyek {project_id}  |  {status}")
        c.drawRightString(PAGE[0] - MARGIN, 8 * MM, f"Halaman {doc.page}")
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=PAGE, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=12 * MM,
                      bottomMargin=15 * MM, title=title, author="Woodcraft Studio").build(
                          s, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
