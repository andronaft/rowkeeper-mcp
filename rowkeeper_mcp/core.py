"""Knitting and crochet math: a Python port of the RowKeeper app's calculators (Dart → Python).

    lib/feature/yarn_math.dart   skeins to buy, yarn left in a ball by weight, enough to finish, gauge adjustment
    lib/feature/shaping.dart     increases and decreases spread evenly across a row or at both edges
    lib/feature/tool_sizes.dart  knitting needle and crochet hook sizes, mm ↔ US (Craft Yarn Council)

The swatch estimate is the one of the web yarn calculator (zhukovskyi.space, assets/calc-more.js), built from the same
yarn_math functions. Pure functions, no I/O.
"""
from dataclasses import dataclass
import math

# Exact definitions (International Yard and Pound Agreement, 1959; NIST Handbook 44, Appendix C).
METRES_PER_YARD = 0.9144
GRAMS_PER_OUNCE = 28.349523125
CM_PER_INCH = 2.54


def yards_to_metres(yd: float) -> float:
    return yd * METRES_PER_YARD


def metres_to_yards(m: float) -> float:
    return m / METRES_PER_YARD


# --- yarn_math.dart -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Skeins:
    needed: float  # length needed with the margin, in the inputs' unit
    exact: float   # exact number of your skeins

    @property
    def skeins(self) -> int:
        return 0 if self.exact <= 0 else math.ceil(self.exact - 1e-9)


def skeins_needed(pattern_skeins: float, pattern_length: float, your_length: float, extra_percent: float = 0) -> Skeins:
    needed = pattern_skeins * pattern_length * (1 + extra_percent / 100)
    return Skeins(needed, 0 if your_length <= 0 else needed / your_length)


def length_left(label_weight: float, label_length: float, remaining_weight: float) -> float:
    return 0 if label_weight <= 0 else remaining_weight * label_length / label_weight


@dataclass(frozen=True)
class Enough:
    needed: float
    spare: float

    @property
    def enough(self) -> bool:
        return self.spare >= 0


def enough_to_finish(used_weight: float, rows_done: int, rows_left: int, have_weight: float) -> Enough:
    needed = 0.0 if rows_done <= 0 else used_weight / rows_done * rows_left
    return Enough(needed, have_weight - needed)


@dataclass(frozen=True)
class Gauge:
    exact: float
    size: float  # the width (or length) the pattern means, in the unit of the gauge span

    @property
    def count(self) -> int:
        # Dart's double.round(): half away from zero.
        return int(math.floor(self.exact + 0.5)) if self.exact >= 0 else -int(math.floor(-self.exact + 0.5))


def adjust_for_gauge(pattern_gauge: float, your_gauge: float, count: float, span: float) -> Gauge:
    if pattern_gauge <= 0:
        return Gauge(0, 0)
    return Gauge(count * your_gauge / pattern_gauge, count / pattern_gauge * span)


def swatch_yarn(swatch_w: float, swatch_h: float, swatch_len: float, width: float, length: float) -> float:
    """Web calculator: yarn = swatch yarn × project area ÷ swatch area."""
    return 0 if swatch_w * swatch_h <= 0 else swatch_len * width * length / (swatch_w * swatch_h)


# --- shaping.dart ---------------------------------------------------------------------------------------------------

NONE, INC, DEC = "none", "inc", "dec"


class ShapingError(Exception):
    """no_change, too_many or edges_odd, as the app's ShapingError."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


@dataclass(frozen=True)
class Segment:
    plain: int
    op: str


@dataclass(frozen=True)
class Part:
    unit: tuple
    times: int = 1


def _uses(op: str, crochet: bool) -> int:
    """Stitches of the row below one shaping uses: M1 none, a crochet inc one, a decrease two."""
    return {NONE: 0, INC: 1 if crochet else 0, DEC: 2}[op]


def _makes(op: str, crochet: bool) -> int:
    return {NONE: 0, INC: 2 if crochet else 1, DEC: 1}[op]


@dataclass(frozen=True)
class ShapedRow:
    parts: list
    before: int
    after: int

    def consumed(self, crochet: bool) -> int:
        return sum(p.times * (s.plain + _uses(s.op, crochet)) for p in self.parts for s in p.unit)

    def made(self, crochet: bool) -> int:
        return sum(p.times * (s.plain + _makes(s.op, crochet)) for p in self.parts for s in p.unit)

    def runs(self) -> list:
        return [s.plain for p in self.parts for _ in range(p.times) for s in p.unit]


def even_shaping(stitches: int, change: int, crochet: bool, flat: bool) -> ShapedRow:
    """Bresenham spread of the plain stitches between |change| increases or decreases; flat rows split the last run
    into halves at both ends."""
    if change == 0:
        raise ShapingError("no_change")
    n = abs(change)
    op = INC if change > 0 else DEC
    plain = stitches - n * _uses(op, crochet)
    if stitches < 1 or plain < 0 or (op == INC and n > stitches):
        raise ShapingError("too_many")
    base, extra = divmod(plain, n)
    runs = [base + ((i + 1) * extra // n - i * extra // n) for i in range(n)]
    segments = []
    if flat:
        last = runs[-1]
        segments.append(Segment(last // 2, op))
        segments += [Segment(r, op) for r in runs[:-1]]
        if last - last // 2 > 0:
            segments.append(Segment(last - last // 2, NONE))
    else:
        segments = [Segment(r, op) for r in runs]
    return ShapedRow(compress(segments), stitches, stitches + change)


def edge_shaping(stitches: int, change: int, crochet: bool) -> ShapedRow:
    """Half the change at each end; knitting keeps one edge stitch outside the shaping."""
    if change == 0:
        raise ShapingError("no_change")
    if change % 2:
        raise ShapingError("edges_odd")
    per_side = abs(change) // 2
    op = INC if change > 0 else DEC
    border = 0 if crochet else 1
    middle = stitches - 2 * border - 2 * per_side * _uses(op, crochet)
    if middle < 0:
        raise ShapingError("too_many")
    segments = [Segment(border, op)]
    segments += [Segment(0, op) for _ in range(1, per_side)]
    segments.append(Segment(middle, op))
    segments += [Segment(0, op) for _ in range(1, per_side)]
    if border > 0:
        segments.append(Segment(border, NONE))
    return ShapedRow([Part((s,)) for s in segments], stitches, stitches + change)


def compress(segments: list, max_unit: int = 6) -> list:
    """[7, 7, 6, 7, 7, 6] → *7, 7, 6* ×2: greedy, the repeat covering the most segments (shortest unit on a tie)."""
    parts = []
    i = 0
    while i < len(segments):
        best_unit, best_times = 1, 1
        u = 1
        while u <= max_unit and i + 2 * u <= len(segments):
            t = 1
            while i + (t + 1) * u <= len(segments) and segments[i:i + u] == segments[i + t * u:i + (t + 1) * u]:
                t += 1
            if t >= 2 and u * t > best_unit * best_times:
                best_unit, best_times = u, t
            u += 1
        parts.append(Part(tuple(segments[i:i + best_unit]), best_times))
        i += best_unit * best_times
    return parts


# The app's English words (lib/l10n/app_en.arb: shapeKnit, shapeKnitInc, shapeKnitDec, shapeSc, shapeCrochetInc…).
def _segment_text(s: Segment, crochet: bool) -> str:
    words = []
    if s.plain > 0:
        words.append(f"{s.plain} sc" if crochet else f"K{s.plain}")
    if s.op != NONE:
        words.append({INC: "inc" if crochet else "M1", DEC: "dec" if crochet else "K2tog"}[s.op])
    return ", ".join(words)


def row_text(r: ShapedRow, crochet: bool) -> str:
    out = []
    for p in r.parts:
        unit = ", ".join(_segment_text(s, crochet) for s in p.unit)
        out.append(unit if p.times == 1 else f"*{unit}* ×{p.times}")
    return ", ".join(out)


# --- tool_sizes.dart (Craft Yarn Council, "Hooks & Needles", checked 22.11.2026) -----------------------------------

NEEDLES = {
    1.5: "000", 1.75: "00", 2: "0", 2.25: "1", 2.75: "2", 3: "", 3.125: "3", 3.25: "3", 3.5: "4", 3.75: "5",
    4: "6", 4.25: "6", 4.5: "7", 5: "8", 5.25: "9", 5.5: "9", 5.75: "10", 6: "10", 6.5: "10½", 7: "", 8: "11",
    9: "13", 10: "15", 12.5: "17", 12.75: "17", 15: "19", 19: "35", 25: "50", 35: "70",
}
HOOKS = {
    2.25: "B-1", 2.5: "", 2.75: "C-2", 3.125: "D", 3.25: "D-3", 3.5: "E-4", 3.75: "F-5", 4: "G-6", 4.25: "G",
    4.5: "7", 5: "H-8", 5.25: "I", 5.5: "I-9", 5.75: "J", 6: "J-10", 6.5: "K-10½", 7: "", 8: "L-11",
    9: "M/N-13", 10: "N/P-15", 11.5: "P-16", 12: "", 15: "P/Q", 15.75: "Q", 16: "Q", 19: "S", 25: "T/U/X", 30: "T/X",
}
ALL_SIZES = sorted(set(NEEDLES) | set(HOOKS))


def nearest_size(mm: float):
    """The table's size nearest to mm (the smaller on a tie); None outside 1–40 mm."""
    if mm < 1 or mm > 40:
        return None
    best = ALL_SIZES[0]
    for s in ALL_SIZES:
        if abs(s - mm) < abs(best - mm) - 1e-9:
            best = s
    return best


def _norm_us(name: str) -> str:
    return name.strip().upper().replace(" ", "").replace("1/2", "½").removeprefix("US").removeprefix("SIZE")


def sizes_for_us(name: str, table: dict) -> list:
    """Metric sizes whose US name matches (a hook letter alone, 'H', matches 'H-8'; a number alone, '8', matches)."""
    q = _norm_us(name)
    if not q:
        return []
    out = []
    for mm, us in table.items():
        if not us:
            continue
        u = us.upper()
        names = {u, *u.replace("/", "-").split("-")}
        if q in names:
            out.append(mm)
    return sorted(out)
