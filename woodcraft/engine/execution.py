"""Perhitungan selama pengerjaan: apa yang masih harus dipotong dan dibeli setelah sebagian sudah dikerjakan."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Piece:
    """Panel yang sudah dipotong. `length` searah serat, kecuali bila `cross_grain`."""
    material: str
    code: str
    name: str
    length: float
    width: float
    cross_grain: bool = False


@dataclass(frozen=True)
class Need:
    material: str
    code: str
    name: str
    length: float
    width: float
    quantity: int
    grain_locked: bool


def _fits(p: Piece, n: Need) -> bool:
    if p.material != n.material:
        return False
    same = p.length == n.length and p.width == n.width
    if n.grain_locked:
        return same and not p.cross_grain
    return same or (p.length == n.width and p.width == n.length)


def reuse(needs: list[Need], pieces: Iterable[Piece]) -> tuple[list[tuple[Need, int]], dict[str, int], list[Piece]]:
    """Pasangkan panel yang sudah ada dengan kebutuhan desain. Hanya ukuran yang persis sama yang dianggap cocok.

    Mengembalikan (kebutuhan dan jumlah yang sudah ada), (kode -> jumlah yang masih harus dipotong), (panel tak terpakai).
    """
    pool = list(pieces)
    left = {n.code: n.quantity for n in needs}
    have = dict.fromkeys(left, 0)
    # Kebutuhan yang terkunci serat memilih lebih dulu karena pilihannya lebih sedikit.
    # Setelah itu, nama yang sama diutamakan karena lubangnya mungkin sudah dibor.
    for n in sorted(needs, key=lambda n: not n.grain_locked):
        for p in sorted((p for p in pool if _fits(p, n)), key=lambda p: p.name != n.name)[: n.quantity]:
            pool.remove(p)
            left[n.code] -= 1
            have[n.code] += 1
    return [(n, have[n.code]) for n in needs if have[n.code]], left, pool


def still_to_buy(need: Decimal, bought: Decimal) -> tuple[Decimal, Decimal]:
    """(kurang, lebih)."""
    diff = need - bought
    return max(diff, Decimal(0)), max(-diff, Decimal(0))
