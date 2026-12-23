"""Optimasi potong. Modul ini tidak mengenal furnitur, hanya persegi, batang, dan mata gergaji.

Di dalam modul, semua ukuran adalah bilangan bulat per 0,1 mm supaya tidak ada galat pembulatan.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from enum import StrEnum


class Quality(StrEnum):
    FEASIBLE = "FEASIBLE"      # satu strategi saja
    BEST_FOUND = "BEST_FOUND"  # terbaik dari banyak strategi, minimum belum terbukti
    OPTIMAL = "OPTIMAL"        # jumlah lembar sama dengan batas bawah yang terbukti


class CuttingError(ValueError):
    pass


def _u(mm_value: float) -> int:
    return round(mm_value * 10)


@dataclass(frozen=True)
class Part:
    code: str
    length: float
    width: float
    quantity: int = 1
    rotatable: bool = False


@dataclass(frozen=True)
class Stock:
    length: float = 2440
    width: float = 1220
    kerf: float = 3
    trim: float = 10

    @property
    def usable(self) -> tuple[float, float]:
        return self.length - 2 * self.trim, self.width - 2 * self.trim


@dataclass(frozen=True)
class Placement:
    """x searah panjang lembar, y searah lebar, diukur dari sudut lembar (termasuk trim)."""
    code: str
    x: float
    y: float
    length: float
    width: float
    rotated: bool


@dataclass(frozen=True)
class Cut:
    """axis 'x' = potong melintang pada jarak x; 'y' = potong memanjang pada jarak y."""
    axis: str
    position: float
    start: float
    end: float


@dataclass
class Sheet:
    placements: list[Placement]
    cuts: list[Cut]
    offcuts: list[tuple[float, float, float, float]]


@dataclass
class Layout:
    stock: Stock
    sheets: list[Sheet]
    strategy: str
    quality: Quality
    lower_bound: int
    strategies_tried: int
    min_offcut: float

    @property
    def parts_area(self) -> float:
        return sum(p.length * p.width for s in self.sheets for p in s.placements)

    @property
    def offcut_area(self) -> float:
        return sum(w * h for s in self.sheets for _, _, w, h in s.offcuts)

    @property
    def usable_area(self) -> float:
        a, b = self.stock.usable
        return a * b * len(self.sheets)

    @property
    def gross_area(self) -> float:
        return self.stock.length * self.stock.width * len(self.sheets)

    @property
    def utilization(self) -> float:
        """Persen luas komponen terhadap luas lembar yang bisa dipakai (setelah trim)."""
        return 100 * self.parts_area / self.usable_area

    @property
    def scrap_percent(self) -> float:
        """Persen lembar utuh yang benar-benar terbuang: bukan komponen dan bukan sisa yang bisa dipakai."""
        return 100 * (1 - (self.parts_area + self.offcut_area) / self.gross_area)


@dataclass
class _Node:
    x: int
    y: int
    w: int
    h: int
    cuts: list[tuple[str, int]] = field(default_factory=list)
    kids: list[_Node] = field(default_factory=list)
    part: tuple[str, bool] | None = None

    def walk(self):
        yield self
        for k in self.kids:
            yield from k.walk()


_ORDERS = {
    "luas": lambda i: (-i[1] * i[2], -max(i[1], i[2])),
    "sisi-panjang": lambda i: (-max(i[1], i[2]), -min(i[1], i[2])),
    "sisi-pendek": lambda i: (-min(i[1], i[2]), -max(i[1], i[2])),
    "panjang": lambda i: (-i[1], -i[2]),
    "lebar": lambda i: (-i[2], -i[1]),
}
_FITS = {
    "best-area": lambda r, w, h: (r.w * r.h - w * h, min(r.w - w, r.h - h)),
    "best-short-side": lambda r, w, h: (min(r.w - w, r.h - h), max(r.w - w, r.h - h)),
    "first-fit": lambda r, w, h: (0, 0),
}
#: True berarti potong melintang lebih dulu (sumbu x).
_SPLITS = {
    "sisa-pendek": lambda dw, dh, w, h: dw <= dh,
    "sisa-panjang": lambda dw, dh, w, h: dw > dh,
    "sisa-terbesar": lambda dw, dh, w, h: dw * (h + dh) >= dh * (w + dw),
    "melintang": lambda dw, dh, w, h: True,
    "memanjang": lambda dw, dh, w, h: False,
}
STRATEGIES = [f"{o}/{f}/{s}" for o in _ORDERS for f in _FITS for s in _SPLITS]


#: Tetap dijalankan walau jumlah lembar sudah minimum, untuk mencari sisa utuh yang lebih besar.
MIN_RESTARTS = 200


def _place(node: _Node, code: str, w: int, h: int, rot: bool, kerf: int, x_first: bool) -> list[_Node]:
    """Letakkan komponen di sudut node lalu belah sisanya. Mengembalikan sisa kosong yang baru."""
    dw, dh = node.w - w, node.h - h
    rw, rh = max(0, dw - kerf), max(0, dh - kerf)
    free = []
    if x_first:
        inner = _Node(node.x, node.y, w, node.h)
        if dw:
            node.cuts.append(("x", node.x + w))
        node.kids.append(inner)
        if rw:
            free.append(_Node(node.x + w + kerf, node.y, rw, node.h))
        if dh:
            inner.cuts.append(("y", node.y + h))
        inner.kids.append(_Node(node.x, node.y, w, h, part=(code, rot)))
        if rh:
            top = _Node(node.x, node.y + h + kerf, w, rh)
            inner.kids.append(top)
            node.kids += free
            return [*free, top]
    else:
        inner = _Node(node.x, node.y, node.w, h)
        if dh:
            node.cuts.append(("y", node.y + h))
        node.kids.append(inner)
        if rh:
            free.append(_Node(node.x, node.y + h + kerf, node.w, rh))
        if dw:
            inner.cuts.append(("x", node.x + w))
        inner.kids.append(_Node(node.x, node.y, w, h, part=(code, rot)))
        if rw:
            right = _Node(node.x + w + kerf, node.y, rw, h)
            inner.kids.append(right)
            node.kids += free
            return [*free, right]
    node.kids += free
    return free


def _pack(items, W, H, kerf, trim, fit, split) -> list[tuple[_Node, list[_Node]]]:
    sheets: list[tuple[_Node, list[_Node]]] = []
    for code, w, h, rot_ok in items:
        options = [(w, h, False)] + ([(h, w, True)] if rot_ok and w != h else [])
        for attempt in range(2):
            target = None
            for _, free in sheets if attempt == 0 else sheets[-1:]:
                best = None
                for r in free:
                    for pw, ph, rot in options:
                        if pw <= r.w and ph <= r.h:
                            score = (*fit(r, pw, ph), r.x, r.y)
                            if best is None or score < best[0]:
                                best = (score, r, pw, ph, rot)
                if best:
                    target = (free, *best[1:])
                    break
            if target:
                break
            root = _Node(trim, trim, W, H)
            sheets.append((root, [root]))
        free, r, pw, ph, rot = target
        free.remove(r)
        free += _place(r, code, pw, ph, rot, kerf, split(r.w - pw, r.h - ph, pw, ph))
    return sheets


def lower_bound(parts: list[Part], stock: Stock) -> int:
    """Batas bawah jumlah lembar yang berlaku untuk pola apa pun, guillotine atau bukan."""
    k = _u(stock.kerf)
    W, H = (_u(v) + k for v in stock.usable)
    # Setiap komponen, bila diperbesar satu kerf, tetap tidak boleh bertumpuk di lembar yang juga diperbesar.
    area = sum((_u(p.length) + k) * (_u(p.width) + k) * p.quantity for p in parts)
    big = 0
    for p in parts:
        a, b = _u(p.length) + k, _u(p.width) + k
        poses = [(a, b)] + ([(b, a)] if p.rotatable else [])
        poses = [(x, y) for x, y in poses if x <= W and y <= H]
        if all(2 * x > W and 2 * y > H for x, y in poses):
            big += p.quantity
    return max(1, math.ceil(area / (W * H)), big, _strip_bound(parts, W, H, k))


def _strip_bound(parts: list[Part], W: int, H: int, k: int) -> int:
    """Komponen yang arahnya terkunci hanya bisa berjajar beberapa lajur per lembar.

    Bila komponen setinggi >= h hanya muat m lajur, jumlah panjangnya tidak boleh melebihi m * W per lembar.
    """
    best = 1
    locked = [(_u(p.length) + k, _u(p.width) + k, p.quantity) for p in parts if not p.rotatable]
    for along, across in ((0, 1), (1, 0)):
        room, stack = (W, H) if along == 0 else (H, W)
        for h in {r[across] for r in locked}:
            total = sum(r[along] * r[2] for r in locked if r[across] >= h)
            best = max(best, math.ceil(total / (stack // h * room)))
    return best


def optimize(parts: list[Part], stock: Stock, strategy: str = "auto", restarts: int = 6000, seed: int = 1,
             min_offcut: float = 150) -> Layout:
    """Cari pola guillotine dengan lembar paling sedikit, lalu sisa utuh terbesar, lalu potongan paling sedikit.

    Pengacakan berhenti lebih awal begitu jumlah lembar mencapai batas bawah. Jumlah percobaan, bukan
    waktu, yang membatasi pencarian, supaya masukan yang sama selalu memberi pola yang sama.
    """
    if not parts:
        raise CuttingError("Tidak ada komponen untuk dipotong")
    if stock.kerf < 0 or stock.trim < 0 or min(stock.usable) <= 0:
        raise CuttingError("Kerf, trim, atau ukuran lembar tidak valid")
    if strategy != "auto" and strategy not in STRATEGIES:
        raise CuttingError(f"Strategi tidak dikenal: {strategy}")
    W, H = (_u(v) for v in stock.usable)
    kerf, trim = _u(stock.kerf), _u(stock.trim)
    items = []
    for p in parts:
        w, h = _u(p.length), _u(p.width)
        if min(w, h) <= 0 or p.quantity < 1:
            raise CuttingError(f"{p.code}: ukuran atau jumlah tidak valid")
        if not (w <= W and h <= H) and not (p.rotatable and h <= W and w <= H):
            raise CuttingError(f"{p.code} {p.length:g} × {p.width:g} mm tidak muat di area pakai "
                               f"{stock.usable[0]:g} × {stock.usable[1]:g} mm")
        items += [(p.code, w, h, p.rotatable)] * p.quantity

    bound = lower_bound(parts, stock)
    best = None
    tried = 0
    min_u = _u(min_offcut)

    def consider(order, fit, split, name):
        nonlocal best, tried
        tried += 1
        sheets = _pack(order, W, H, kerf, trim, _FITS[fit], _SPLITS[split])
        offcut = max((r.w * r.h for _, free in sheets for r in free if min(r.w, r.h) >= min_u), default=0)
        cuts = sum(len(n.cuts) for root, _ in sheets for n in root.walk())
        score = (len(sheets), -offcut, cuts)
        if best is None or score < best[0]:
            best = (score, sheets, name)

    for name in STRATEGIES if strategy == "auto" else [strategy]:
        o, f, s = name.split("/")
        consider(sorted(items, key=_ORDERS[o]), f, s, name)
    if strategy == "auto":
        rng = random.Random(seed)
        for i in range(restarts):
            if i >= MIN_RESTARTS and best[0][0] == bound:
                break
            o, f, s = (rng.choice(list(d)) for d in (_ORDERS, _FITS, _SPLITS))
            noise = rng.uniform(0.05, 0.45)
            # Acak ukuran semu saat mengurutkan; ukuran asli tidak berubah.
            keyed = [(_ORDERS[o]((c, w * rng.uniform(1 - noise, 1 + noise), h * rng.uniform(1 - noise, 1 + noise), r)),
                      n, (c, w, h, r)) for n, (c, w, h, r) in enumerate(items)]
            consider([k[2] for k in sorted(keyed)], f, s, f"acak:{o}/{f}/{s}")

    _, sheets, name = best
    quality = (Quality.OPTIMAL if len(sheets) == bound
               else Quality.BEST_FOUND if strategy == "auto" else Quality.FEASIBLE)
    layout = Layout(stock, [_export(root, free, stock, min_u) for root, free in sheets], name, quality, bound,
                    tried, min_offcut)
    problems = verify(layout, parts)
    if problems:  # pagar terakhir: pola yang salah tidak boleh keluar dari mesin
        raise AssertionError("; ".join(problems))
    return layout


def _export(root: _Node, free: list[_Node], stock: Stock, min_u: int) -> Sheet:
    placements, cuts = [], []
    if stock.trim:
        L, B, t = stock.length, stock.width, stock.trim
        cuts += [Cut("y", t, 0, L), Cut("y", B - t, 0, L), Cut("x", t, t, B - t), Cut("x", L - t, t, B - t)]
    for n in root.walk():
        for axis, pos in n.cuts:
            a, b = (n.y, n.y + n.h) if axis == "x" else (n.x, n.x + n.w)
            cuts.append(Cut(axis, pos / 10, a / 10, b / 10))
        if n.part:
            placements.append(Placement(n.part[0], n.x / 10, n.y / 10, n.w / 10, n.h / 10, n.part[1]))
    off = [(r.x / 10, r.y / 10, r.w / 10, r.h / 10) for r in free if min(r.w, r.h) >= min_u]
    return Sheet(placements, cuts, sorted(off, key=lambda r: -r[2] * r[3]))


def verify(layout: Layout, parts: list[Part]) -> list[str]:
    """Pemeriksa mandiri: hanya membaca koordinat akhir, tidak memakai struktur milik optimizer."""
    out = []
    k = _u(layout.stock.kerf)
    t = _u(layout.stock.trim)
    L, B = _u(layout.stock.length), _u(layout.stock.width)
    spec = {p.code: p for p in parts}
    count = dict.fromkeys(spec, 0)
    for no, sheet in enumerate(layout.sheets, 1):
        rects = []
        for p in sheet.placements:
            src = spec.get(p.code)
            if src is None:
                out.append(f"lembar {no}: {p.code} tidak ada di daftar potong")
                continue
            count[p.code] += 1
            want = (src.width, src.length) if p.rotated else (src.length, src.width)
            if (_u(p.length), _u(p.width)) != tuple(map(_u, want)):
                out.append(f"lembar {no}: ukuran {p.code} berubah")
            if p.rotated and not src.rotatable:
                out.append(f"lembar {no}: {p.code} diputar melawan arah serat")
            x, y, w, h = map(_u, (p.x, p.y, p.length, p.width))
            if x < t or y < t or x + w > L - t or y + h > B - t:
                out.append(f"lembar {no}: {p.code} keluar dari area pakai")
            rects.append((x, y, w, h, p.code))
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                gap_x = max(b[0] - a[0] - a[2], a[0] - b[0] - b[2])
                gap_y = max(b[1] - a[1] - a[3], a[1] - b[1] - b[3])
                if max(gap_x, gap_y) < k:
                    out.append(f"lembar {no}: jarak {a[4]} dan {b[4]} kurang dari kerf")
        if not _separable(rects, k):
            out.append(f"lembar {no}: pola tidak bisa dipotong lurus dari tepi ke tepi")
    for code, p in spec.items():
        if count[code] != p.quantity:
            out.append(f"{code}: {count[code]} dari {p.quantity} buah ditempatkan")
    return out


def _separable(rects, k: int) -> bool:
    if len(rects) <= 1:
        return True
    for axis in (0, 1):
        for r in rects:
            edge = r[axis] + r[axis + 2]
            left = [q for q in rects if q[axis] + q[axis + 2] <= edge]
            right = [q for q in rects if q[axis] >= edge + k]
            if right and len(left) + len(right) == len(rects):
                return _separable(left, k) and _separable(right, k)
    return False


def prove_minimum(parts: list[Part], stock: Stock, sheets: int, seconds: float = 30) -> bool | None:
    """Buktikan bahwa `sheets - 1` lembar mustahil, bahkan tanpa syarat guillotine.

    True = terbukti minimum. None = tidak terbukti (waktu habis, atau ada pola non-guillotine yang muat).
    """
    if sheets <= lower_bound(parts, stock):
        return True
    from ortools.sat.python import cp_model  # berat, jadi dimuat hanya saat dipakai
    n, k = sheets - 1, _u(stock.kerf)
    W, H = (_u(v) + k for v in stock.usable)
    model = cp_model.CpModel()
    # Lembar dijajarkan pada sumbu x. Batas antarlembar ditegakkan lewat x = lembar * W + posisi.
    xs, ys = [], []
    for p in parts:
        prev = None
        for i in range(p.quantity):
            tag = f"{p.code}.{i}"
            s = model.new_int_var(0, n - 1, f"s{tag}")
            off = model.new_int_var(0, W, f"o{tag}")
            x = model.new_int_var(0, n * W, f"x{tag}")
            y = model.new_int_var(0, H, f"y{tag}")
            model.add(x == s * W + off)
            a, b = _u(p.length) + k, _u(p.width) + k
            lits = []
            for pw, ph in [(a, b)] + ([(b, a)] if p.rotatable and a != b else []):
                if pw > W or ph > H:
                    continue
                lit = model.new_bool_var(f"r{tag}{pw}")
                xs.append(model.new_optional_fixed_size_interval_var(x, pw, lit, f"ix{tag}{pw}"))
                ys.append(model.new_optional_fixed_size_interval_var(y, ph, lit, f"iy{tag}{pw}"))
                model.add(off + pw <= W).only_enforce_if(lit)
                model.add(y + ph <= H).only_enforce_if(lit)
                lits.append(lit)
            model.add_exactly_one(lits)
            if prev is not None:
                model.add(prev <= s)  # komponen kembar dapat ditukar
            prev = s
    model.add_no_overlap_2d(xs, ys)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    return True if solver.solve(model) == cp_model.INFEASIBLE else None


@dataclass
class BarLayout:
    """Pola 1D untuk bilah WPC dan kayu solid."""
    stock_length: float
    kerf: float
    bars: list[list[tuple[str, float]]]
    lower_bound: int
    quality: Quality

    def leftover(self, bar) -> float:
        used = sum(_u(length) for _, length in bar) + _u(self.kerf) * len(bar)
        return max(0, _u(self.stock_length) - used) / 10

    def as_sheet(self, bar, widths: dict[str, float]) -> tuple[list[Placement], list[Cut], list]:
        """Batang dalam bentuk yang sama dengan lembaran: potongan berjajar pada sumbu x."""
        places, x = [], 0.0
        for code, length in bar:
            places.append(Placement(code, round(x, 1), 0, length, widths[code], False))
            x += length + self.kerf
        return places, [], [(round(x, 1), 0, self.leftover(bar), 0)]


def optimize_bars(parts: list[tuple[str, float, int]], stock_length: float, kerf: float) -> BarLayout:
    """Best-fit decreasing. Parts = (kode, panjang, jumlah)."""
    L, k = _u(stock_length) + _u(kerf), _u(kerf)
    items = sorted(((_u(ln) + k, code, ln) for code, ln, q in parts for _ in range(q)), reverse=True)
    if not items:
        raise CuttingError("Tidak ada bilah untuk dipotong")
    if items[0][0] > L:
        raise CuttingError(f"{items[0][1]} {items[0][2]:g} mm lebih panjang dari batang {stock_length:g} mm")
    bars, room = [], []
    for size, code, ln in items:
        fit = [i for i, r in enumerate(room) if r >= size]
        if fit:
            i = min(fit, key=lambda j: room[j])
        else:
            bars.append([])
            room.append(L)
            i = len(bars) - 1
        bars[i].append((code, ln))
        room[i] -= size
    bound = max(math.ceil(sum(i[0] for i in items) / L), sum(1 for i in items if 2 * i[0] > L))
    return BarLayout(stock_length, kerf, bars, bound,
                     Quality.OPTIMAL if len(bars) == bound else Quality.BEST_FOUND)
