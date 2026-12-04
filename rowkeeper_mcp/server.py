"""RowKeeper MCP: knitting and crochet math as a read-only MCP server (Python MCP SDK 2.x).

    pip install -r requirements.txt && python server.py      # http://127.0.0.1:8000/mcp
    python server.py --stdio                                 # for Claude Desktop, Cursor and other local clients
The Dre Dev MCP host imports this package next to the other apps' servers and mounts build_app() at /rowkeeper.

Pure arithmetic on the user's numbers: nothing is stored, nothing is logged with the inputs, nothing is sent anywhere.
"""
import os
import sys
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import core as k
from .links import AppLinks, WEBSITE_URL, app_links

MAX_LENGTH = 1e6   # yards or metres: far above any project, low enough that no call can strain the server
MAX_WEIGHT = 1e5   # grams or ounces
MAX_SIZE = 1e4     # cm or inches
MAX_STITCHES = 5000
MAX_ROWS = 100000
MAX_SHAPING_ROWS = 100
Count = Annotated[float, Field(gt=0, le=MAX_ROWS, allow_inf_nan=False)]
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def _ro(title: str) -> ToolAnnotations:
    """READ_ONLY with the tool's title: directories (Claude's) read annotations.title."""
    return READ_ONLY.model_copy(update={"title": title})
ESTIMATE = ("An estimate: ribbing, cables, lace and rows that get longer use yarn differently from plain rows. "
            "Buy one dye lot and keep a margin.")

server = MCPServer(
    name="rowkeeper",
    title="RowKeeper: knitting and crochet calculator",
    version="0.1.0",
    website_url=WEBSITE_URL,
    instructions=(
        "Knitting and crochet math from the RowKeeper row counter app: how many skeins or balls to buy when you "
        "substitute yarn or estimate a project from a swatch, how much yarn is left in a ball by weight and whether "
        "it lasts to the end, a pattern's stitch and row counts recalculated for your gauge, increases or decreases "
        "spread evenly across a row written out as an instruction (K7, M1 or 6 sc, inc), and knitting needle and "
        "crochet hook sizes in mm and US. Ask the user for the ball band numbers (length and weight) or the gauge "
        "when they are missing instead of guessing a yarn weight. Yarn amounts are estimates: say to keep a margin "
        "and buy one dye lot."
    ),
)


def _r(x: float, digits: int = 1) -> float:
    return round(x, digits)


# --- yarn needed ----------------------------------------------------------------------------------------------------

class YarnNeeded(BaseModel):
    method: str
    length_needed_yards: float = Field(description="With the extra margin")
    length_needed_metres: float
    exact_skeins: float = Field(description="Exact number of your skeins, e.g. 4.78")
    skeins_to_buy: int
    weight_needed_grams: float | None = Field(None, description="When your skein's weight is given")
    swatch_yarn_length: float | None = Field(None, description="Swatch mode: yarn in the swatch, in length_unit")
    length_unit: str
    warnings: list[str]
    note: str
    more: AppLinks


@server.tool(title="Yarn needed: skeins to buy for a pattern or from a swatch", annotations=_ro("Yarn needed: skeins to buy for a pattern or from a swatch"))
def calculate_yarn_needed(
    your_skein_length: float = Field(gt=0, le=MAX_LENGTH, allow_inf_nan=False,
                                     description="Length of one skein/ball of the yarn you will use (ball band)"),
    length_unit: Literal["yd", "m"] = Field("yd", description="Unit of every length you give (yards or metres)"),
    your_skein_weight_g: float | None = Field(None, gt=0, le=MAX_WEIGHT, allow_inf_nan=False,
                                              description="Weight of one skein in grams, for the weight needed and "
                                                          "for swatch mode"),
    pattern_skeins: float | None = Field(None, gt=0, le=10000, allow_inf_nan=False,
                                         description="Pattern mode: skeins the pattern asks for (or 1 with the "
                                                     "pattern's total length)"),
    pattern_skein_length: float | None = Field(None, gt=0, le=MAX_LENGTH, allow_inf_nan=False,
                                               description="Pattern mode: length per skein of the pattern's yarn, "
                                                           "or the pattern's total yardage"),
    swatch_weight_g: float | None = Field(None, gt=0, le=MAX_WEIGHT, allow_inf_nan=False,
                                          description="Swatch mode: weight of your swatch in grams"),
    swatch_width: float | None = Field(None, gt=0, le=MAX_SIZE, allow_inf_nan=False),
    swatch_height: float | None = Field(None, gt=0, le=MAX_SIZE, allow_inf_nan=False),
    project_width: float | None = Field(None, gt=0, le=MAX_SIZE, allow_inf_nan=False,
                                        description="Swatch mode: finished width (same unit as the swatch); a hat: "
                                                    "head circumference"),
    project_length: float | None = Field(None, gt=0, le=MAX_SIZE, allow_inf_nan=False),
    extra_percent: float = Field(10, ge=0, le=100, allow_inf_nan=False,
                                 description="Safety margin for cast-on, seams, ends and tension; 10 % is usual"),
) -> YarnNeeded:
    """How many skeins or balls of yarn to buy for a knitting or crochet project, in yards, metres and grams. Two
    ways: yarn substitution (the pattern asks for N skeins of X yards, your yarn has Y yards a skein: skeins =
    ⌈N × X × (1 + extra %) ÷ Y⌉) or from a swatch in your own yarn and stitch (swatch yarn = swatch weight × ball
    length ÷ ball weight; project yarn = swatch yarn × project area ÷ swatch area). Works for scarves, hats,
    sweaters and blankets; no yardage table, only your ball band and scale."""
    warnings: list[str] = []
    swatch_len = None
    if pattern_skeins is not None and pattern_skein_length is not None:
        base = pattern_skeins * pattern_skein_length
        method = "Pattern yarn: skeins × length per skein × (1 + extra %) ÷ your skein length, rounded up."
    elif None not in (swatch_weight_g, swatch_width, swatch_height, project_width, project_length):
        if your_skein_weight_g is None:
            raise ToolError("Swatch mode needs your_skein_weight_g (the ball band's weight) to turn the swatch's "
                            "grams into length.")
        swatch_len = k.length_left(your_skein_weight_g, your_skein_length, swatch_weight_g)
        base = k.swatch_yarn(swatch_width, swatch_height, swatch_len, project_width, project_length)
        method = ("From a swatch: swatch yarn = swatch weight × ball length ÷ ball weight; project yarn = swatch yarn "
                  "× project area ÷ swatch area; then the extra margin, rounded up to whole skeins.")
        if project_width * project_length < swatch_width * swatch_height:
            warnings.append("The project is smaller than the swatch: check the sizes are in the same unit.")
    else:
        raise ToolError("Give pattern_skeins and pattern_skein_length (yarn substitution), or swatch_weight_g, "
                        "swatch_width, swatch_height, project_width and project_length (estimate from a swatch).")
    r = k.skeins_needed(1, base, your_skein_length, extra_percent)
    yards = r.needed if length_unit == "yd" else k.metres_to_yards(r.needed)
    weight = r.needed / your_skein_length * your_skein_weight_g if your_skein_weight_g else None
    if r.skeins > 1000:
        warnings.append("More than 1000 skeins: check the units of the lengths.")
    return YarnNeeded(
        method=method,
        length_needed_yards=_r(yards), length_needed_metres=_r(k.yards_to_metres(yards)),
        exact_skeins=_r(r.exact, 2), skeins_to_buy=r.skeins,
        weight_needed_grams=_r(weight) if weight is not None else None,
        swatch_yarn_length=_r(swatch_len, 2) if swatch_len is not None else None,
        length_unit=length_unit, warnings=warnings, note=ESTIMATE, more=app_links("yarn_needed"),
    )


# --- yarn left ------------------------------------------------------------------------------------------------------

class YarnLeft(BaseModel):
    length_left: float | None = Field(None, description="Length left in the ball, in length_unit")
    length_left_other_unit: str | None = None
    weight_needed: float | None = Field(None, description="Weight the remaining rows take, in weight_unit")
    spare_weight: float | None = Field(None, description="Have minus needed: positive spare, negative short")
    enough: bool | None = None
    rows_the_yarn_lasts: float | None = None
    weight_unit: str
    length_unit: str
    method: str
    warnings: list[str]
    more: AppLinks


@server.tool(title="Yarn left in a ball and will it last (yarn chicken)", annotations=_ro("Yarn left in a ball and will it last (yarn chicken)"))
def check_yarn_left(
    remaining_weight: float = Field(ge=0, le=MAX_WEIGHT, allow_inf_nan=False,
                                    description="What the yarn you have weighs now, without the ball band"),
    weight_unit: Literal["g", "oz"] = "g",
    label_weight: float | None = Field(None, gt=0, le=MAX_WEIGHT, allow_inf_nan=False,
                                       description="Ball band weight, e.g. 100 (g) or 3.5 (oz)"),
    label_length: float | None = Field(None, gt=0, le=MAX_LENGTH, allow_inf_nan=False,
                                       description="Ball band length, e.g. 220"),
    length_unit: Literal["yd", "m"] = "yd",
    used_weight: float | None = Field(None, gt=0, le=MAX_WEIGHT, allow_inf_nan=False,
                                      description="Weight the yarn lost over rows_done (weigh, knit, weigh again)"),
    rows_done: int | None = Field(None, ge=1, le=MAX_ROWS, description="Rows worked between the two weighings"),
    rows_left: int | None = Field(None, ge=0, le=MAX_ROWS, description="Rows still to work"),
) -> YarnLeft:
    """Yarn chicken: how many yards or metres are left in a partly used ball from its weight (length left =
    remaining weight × ball band length ÷ ball band weight) and whether the yarn will last to the end of the
    project by the weigh–knit–weigh method (yarn per row = weight used ÷ rows worked; needed = yarn per row × rows
    to go; compared with what you have). Grams or ounces, yards or metres."""
    if label_weight is None and used_weight is None:
        raise ToolError("Give label_weight and label_length (length left in the ball), or used_weight, rows_done "
                        "and rows_left (will the yarn last), or both.")
    warnings: list[str] = []
    out = YarnLeft(weight_unit=weight_unit, length_unit=length_unit, warnings=warnings, more=app_links("yarn_left"),
                   method="")
    methods = []
    if label_weight is not None:
        if label_length is None:
            raise ToolError("label_length is needed with label_weight.")
        left = k.length_left(label_weight, label_length, remaining_weight)
        out.length_left = _r(left)
        other = k.yards_to_metres(left) if length_unit == "yd" else k.metres_to_yards(left)
        out.length_left_other_unit = f"{other:.1f} {'m' if length_unit == 'yd' else 'yd'}"
        methods.append("Length left = remaining weight × ball band length ÷ ball band weight.")
    if used_weight is not None:
        if rows_done is None or rows_left is None:
            raise ToolError("used_weight needs rows_done and rows_left.")
        e = k.enough_to_finish(used_weight, rows_done, rows_left, remaining_weight)
        out.weight_needed, out.spare_weight, out.enough = _r(e.needed, 2), _r(e.spare, 2), e.enough
        out.rows_the_yarn_lasts = _r(remaining_weight / (used_weight / rows_done), 1)
        methods.append("Weigh–knit–weigh: needed = weight used ÷ rows worked × rows to go; spare = have − needed.")
        if weight_unit == "g" and used_weight < 5:
            warnings.append("Less than 5 g measured: on a kitchen scale in whole grams, weigh again after more rows.")
        warnings.append("Rows that get longer (a shawl with increases) take more than the average of the earlier "
                        "rows; the bind-off, seams and ends need yarn too.")
    out.method = " ".join(methods)
    return out


# --- gauge ----------------------------------------------------------------------------------------------------------

class GaugeLine(BaseModel):
    pattern_count: float
    your_count: int
    exact: float
    measures: float = Field(description="Width (stitches) or length (rows) the pattern means, in span_unit")


class GaugeResult(BaseModel):
    span: str
    span_unit: str
    stitches: list[GaugeLine]
    rows: list[GaugeLine]
    your_stitch_gauge_per_inch: float
    your_stitch_gauge_per_10cm: float
    your_row_gauge_per_inch: float | None
    your_row_gauge_per_10cm: float | None
    method: str
    warnings: list[str]
    more: AppLinks


@server.tool(title="Convert a pattern to your gauge (stitches and rows)", annotations=_ro("Convert a pattern to your gauge (stitches and rows)"))
def convert_pattern_for_gauge(
    pattern_stitch_gauge: float = Field(gt=0, le=200, allow_inf_nan=False,
                                        description="Pattern gauge: stitches over the span (10 cm or 4 in)"),
    your_stitch_gauge: float = Field(gt=0, le=200, allow_inf_nan=False,
                                     description="Your swatch: stitches over the same span"),
    stitch_counts: list[Count] = Field(min_length=1, max_length=30,
                                       description="Stitch counts from the pattern to convert (cast-on etc.)"),
    span: Literal["10cm", "4in", "1in"] = Field("10cm", description="What the gauge is measured over"),
    pattern_row_gauge: float | None = Field(None, gt=0, le=300, allow_inf_nan=False),
    your_row_gauge: float | None = Field(None, gt=0, le=300, allow_inf_nan=False),
    row_counts: list[Count] = Field(default_factory=list, max_length=30,
                                    description="Row counts from the pattern to convert"),
) -> GaugeResult:
    """Knitting or crochet gauge conversion: a pattern written for another gauge, recalculated for your swatch so
    the piece comes out the size the pattern means. Your count = pattern count × your gauge ÷ pattern gauge
    (rounded to whole stitches); the size it means = pattern count ÷ pattern gauge × span. Gauge per 10 cm, per
    4 inches or per inch, with stitches per inch ↔ per 10 cm."""
    span_len, unit = {"10cm": (10.0, "cm"), "4in": (4.0, "in"), "1in": (1.0, "in")}[span]
    span_cm = span_len if unit == "cm" else span_len * k.CM_PER_INCH

    def lines(pg, yg, counts):
        out = []
        for c in counts:
            g = k.adjust_for_gauge(pg, yg, c, span_len)
            out.append(GaugeLine(pattern_count=c, your_count=g.count, exact=_r(g.exact, 2), measures=_r(g.size, 1)))
        return out

    warnings = []
    if row_counts and (pattern_row_gauge is None or your_row_gauge is None):
        raise ToolError("row_counts need pattern_row_gauge and your_row_gauge.")
    ratio = your_stitch_gauge / pattern_stitch_gauge
    if ratio > 1.5 or ratio < 2 / 3:
        warnings.append("Your gauge is far from the pattern's: a different needle or hook size, or a different "
                        "yarn weight, usually fits better than recalculating.")
    rows = lines(pattern_row_gauge, your_row_gauge, row_counts) if row_counts else []
    per_inch = lambda g: _r(g / span_cm * k.CM_PER_INCH, 2)
    per_10 = lambda g: _r(g / span_cm * 10, 2)
    return GaugeResult(
        span=span, span_unit=unit,
        stitches=lines(pattern_stitch_gauge, your_stitch_gauge, stitch_counts), rows=rows,
        your_stitch_gauge_per_inch=per_inch(your_stitch_gauge), your_stitch_gauge_per_10cm=per_10(your_stitch_gauge),
        your_row_gauge_per_inch=per_inch(your_row_gauge) if your_row_gauge else None,
        your_row_gauge_per_10cm=per_10(your_row_gauge) if your_row_gauge else None,
        method="Your count = pattern count × your gauge ÷ pattern gauge, rounded to whole stitches. Repeats and "
               "shaping may need the count moved to the nearest multiple of the stitch repeat.",
        warnings=warnings, more=app_links("gauge"),
    )


# --- shaping --------------------------------------------------------------------------------------------------------

class ShapingRowOut(BaseModel):
    row: int | None = Field(None, description="Row (or round) number, in a shaping plan")
    instruction: str
    stitches_before: int
    stitches_after: int
    plain_runs: list[int] = Field(description="Plain stitches between the shapings, in order")


class ShapingResult(BaseModel):
    craft: str
    placement: str
    instruction: str = Field(description="The first shaping row written out, e.g. 'K3, M1, *K7, M1* ×11, K4'")
    stitches_before: int
    stitches_after: int
    plan: list[ShapingRowOut] = Field(description="Every shaping row when times > 1, with the stitches it leaves")
    final_stitches: int
    abbreviations: str
    method: str
    more: AppLinks


ERRORS = {
    "no_change": "Nothing to add or take away: give a change other than 0.",
    "too_many": "Too many increases or decreases for this many stitches.",
    "edges_odd": "At both edges the change is split in two halves: use an even number.",
}


@server.tool(title="Increase or decrease evenly across a row", annotations=_ro("Increase or decrease evenly across a row"))
def space_increases_evenly(
    stitches: int = Field(ge=1, le=MAX_STITCHES, description="Stitches on the needle (or in the round) now"),
    change: int = Field(ge=-MAX_STITCHES, le=MAX_STITCHES,
                        description="Stitches to add (positive, increases) or take away (negative, decreases) in "
                                    "one row"),
    craft: Literal["knitting", "crochet"] = "knitting",
    placement: Literal["evenly_flat", "evenly_round", "edges"] = Field(
        "evenly_flat", description="evenly_flat: across a row worked flat; evenly_round: in the round; edges: half "
                                   "at each end"),
    every_rows: int = Field(1, ge=1, le=1000, description="Plan: repeat the shaping every N rows"),
    times: int = Field(1, ge=1, le=MAX_SHAPING_ROWS, description="Plan: how many shaping rows"),
    from_row: int = Field(1, ge=1, le=MAX_ROWS, description="Plan: row of the first shaping row"),
) -> ShapingResult:
    """Increase or decrease evenly calculator for knitting and crochet: spreads N increases (M1, or inc = 2 sc in
    one stitch) or decreases (K2tog, or sc2tog/dec) as evenly as they go across a row of S stitches and writes the
    row out with repeats, e.g. 84 sts + 12 in the round = '*K7, M1* ×12'. The plain stitches between shapings
    differ by one at most (Bresenham spread); worked flat, the last run is split between both ends so the piece
    stays symmetric. Also shaping at both edges (K1, M1 … M1, K1), and a plan of shaping every N rows with the stitch
    count after each one."""
    crochet = craft == "crochet"
    final = stitches + times * change
    if final > MAX_STITCHES:  # too few is caught row by row below, with the row that can't be worked
        raise ToolError(f"After {times} shaping rows there would be {final} stitches: that can't be worked.")
    plan = []
    first = None
    for i in range(times):
        before = stitches + i * change
        try:
            if placement == "edges":
                r = k.edge_shaping(before, change, crochet)
            else:
                r = k.even_shaping(before, change, crochet, flat=placement == "evenly_flat")
        except k.ShapingError as e:
            where = f" (shaping row {i + 1}, {before} stitches)" if i else ""
            raise ToolError(ERRORS[e.kind] + where)
        first = first or r
        if times > 1:
            plan.append(ShapingRowOut(row=from_row + i * every_rows, instruction=k.row_text(r, crochet),
                                      stitches_before=r.before, stitches_after=r.after, plain_runs=r.runs()))
    abbreviations = ("sc = single crochet, inc = 2 sc in one stitch, dec = sc2tog (2 sts worked together)" if crochet
                     else "K = knit, M1 = make one (lifted bar between stitches), K2tog = knit 2 together; *…* ×N "
                          "= repeat N times")
    return ShapingResult(
        craft=craft, placement=placement, instruction=k.row_text(first, crochet),
        stitches_before=first.before, stitches_after=first.after, plan=plan, final_stitches=final,
        abbreviations=abbreviations,
        method="Plain stitches = stitches − stitches the shapings use (M1 none, crochet inc 1, decrease 2), shared "
               "out evenly with the remainder mixed through the row; worked flat, the last run is split at both "
               "ends. Edges: knitting keeps one edge stitch outside the shaping.",
        more=app_links("shaping"),
    )


# --- needle and hook sizes ------------------------------------------------------------------------------------------

class ToolSize(BaseModel):
    mm: float
    needle_us: str | None
    hook_us: str | None


class ToolSizeResult(BaseModel):
    query: str
    exact: bool = Field(description="False when the nearest size in the table is given instead")
    sizes: list[ToolSize]
    source: str
    note: str
    more: AppLinks


def _size(mm: float) -> ToolSize:
    return ToolSize(mm=mm, needle_us=k.NEEDLES.get(mm) or None, hook_us=k.HOOKS.get(mm) or None)


@server.tool(title="Knitting needle and crochet hook sizes, mm ↔ US", annotations=_ro("Knitting needle and crochet hook sizes, mm ↔ US"))
def convert_needle_hook_size(
    mm: float | None = Field(None, gt=0, le=100, allow_inf_nan=False, description="Size in millimetres"),
    us_size: str | None = Field(None, min_length=1, max_length=20,
                                description="US name: a needle number ('8', '10½') or a hook letter ('H-8', 'H')"),
    tool: Literal["needle", "hook", "both"] = "both",
) -> ToolSizeResult:
    """Knitting needle and crochet hook size chart, metric mm ↔ US sizes, from the Craft Yarn Council's 'Hooks &
    Needles' standard: e.g. 5 mm = US 8 needle = H-8 hook; 6.5 mm = US 10½. Gives the nearest standard size for
    millimetres in between, or every metric size for a US number or hook letter."""
    if (mm is None) == (us_size is None):
        raise ToolError("Give either mm or us_size.")
    if mm is not None:
        near = k.nearest_size(mm)
        if near is None:
            raise ToolError("Not a needle or hook size: the table runs from 1.5 to 35 mm.")
        sizes, exact, query = [_size(near)], abs(near - mm) < 1e-9, f"{mm:g} mm"
    else:
        tables = {"needle": [k.NEEDLES], "hook": [k.HOOKS], "both": [k.NEEDLES, k.HOOKS]}[tool]
        found = sorted({s for t in tables for s in k.sizes_for_us(us_size, t)})
        if not found:
            raise ToolError(f"No US size '{us_size}' in the Craft Yarn Council table for {tool}.")
        sizes, exact, query = [_size(s) for s in found], True, f"US {us_size}"
    return ToolSizeResult(
        query=query, exact=exact, sizes=sizes,
        source="Craft Yarn Council, Hooks & Needles (craftyarncouncil.com/standards/hooks-and-needles), "
               "checked 22.11.2026",
        note="US letters and numbers vary between makers; the millimetres are the accurate measure. Steel lace "
             "hooks are numbered the other way round and are not in this table.",
        more=app_links("tool_sizes"),
    )


# Plain-text routes next to /mcp: the OpenAI domain check and a health check for the proxy and uptime monitors.
from starlette.requests import Request
from starlette.responses import PlainTextResponse


@server.custom_route("/.well-known/openai-apps-challenge", methods=["GET"])
async def openai_apps_challenge(request: Request) -> PlainTextResponse:
    token = os.environ.get("OPENAI_APPS_CHALLENGE", "").strip()
    return PlainTextResponse(token, status_code=200 if token else 404)


@server.custom_route("/health", methods=["GET"])
async def health(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


def build_app():
    """PUBLIC_HOST (e.g. mcp.zhukovskyi.space) is the Host the proxy passes; other hosts are refused (DNS rebinding
    protection). Without it only localhost works."""
    from mcp.server.transport_security import TransportSecuritySettings

    port = os.environ.get("PORT", "8000")
    hosts = ["127.0.0.1", f"127.0.0.1:{port}", "localhost", f"localhost:{port}"]
    origins = ["https://chatgpt.com", "https://chat.openai.com", "https://platform.openai.com", "https://claude.ai"]
    origins += [o.strip() for o in os.environ.get("EXTRA_ALLOWED_ORIGINS", "").split(",") if o.strip()]
    public = os.environ.get("PUBLIC_HOST", "").strip()
    if public:
        hosts.append(public)
        origins.append(f"https://{public}")
    security = TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)
    app = server.streamable_http_app(stateless_http=True, json_response=True, transport_security=security,
                                     host=os.environ.get("HOST", "127.0.0.1"),
                                     streamable_http_path=os.environ.get("MCP_PATH", "/mcp"))
    return NoStreamOnGet(app)  # .app is the inner Starlette app; the multi-server host starts its lifespan


class NoStreamOnGet:
    """Stateless JSON server: GET on the MCP path answers 405 at once instead of holding an event stream open."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "GET" and scope["path"].rstrip("/").endswith("/mcp"):
            await PlainTextResponse("MCP endpoint: send JSON-RPC with POST.", status_code=405,
                                    headers={"Allow": "POST"})(scope, receive, send)
            return
        await self.app(scope, receive, send)


def main():
    if "--stdio" in sys.argv:
        server.run("stdio")
    else:
        import uvicorn

        uvicorn.run(build_app(), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")),
                    proxy_headers=True, forwarded_allow_ips="127.0.0.1", access_log=True)
