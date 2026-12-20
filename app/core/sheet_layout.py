"""Where everything goes on the worksheet.

One plan serves both the Excel writer and the on-screen preview, so the
preview shows the sheet exactly as the file will be laid out.

Rows and columns are 1-based; pixel sizes are Excel's 96-dpi pixels.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field

from openpyxl.utils import column_index_from_string, get_column_letter

from app.core.models import CM_TO_PX_96

# Excel sizes columns and rows differently on Windows and on the Mac, so the
# sheet is modelled in one of two "flavours", chosen by the system the program
# runs on (``excel_flavour``). Every geometry function takes the flavour as its
# last argument and uses ``excel_flavour()`` when it is left out.
#   windows: columns in whole px from a width in characters (MDW 7 px per
#            character, 5 px padding); rows in whole px (1 pt = 4/3 px).
#   mac:     columns and rows in whole points (1 pt = 4/3 px at 96 dpi).
# All sizes the program works with are px at 96 dpi (floats: 53 pt = 70.67 px).
WINDOWS, MAC = "windows", "mac"
EMU_PER_PX = 9525
EMU_PER_PT = 12700


def system_flavour(platform: str) -> str:
    return MAC if platform == "darwin" else WINDOWS


def excel_flavour() -> str:
    """The Excel the pictures are laid out for: the one of the system we run on
    (macOS: "mac", everything else: "windows"). The one place that decides."""
    return system_flavour(sys.platform)


def _flavour(flavour: str | None) -> str:
    flavour = flavour or excel_flavour()
    if flavour not in (WINDOWS, MAC):
        raise ValueError(f"unknown Excel flavour {flavour!r}")
    return flavour


# Excel for Windows measures a column in "characters" of the workbook's default
# font: the width of its widest digit (MDW, in px) is the unit. 7 px is Calibri
# 11 at 96 dpi. This constant is the only place that assumes it.
MDW = 7
CELL_PADDING_PX = 5                   # Excel adds 5 px of padding (2 * ceil(MDW / 4) + 1)
DEFAULT_BASE_COL_CHARS = 8            # sheetFormatPr baseColWidth when the file doesn't say

# Excel for Mac: a column of ``width`` is round(6 * width) whole points (see
# ``file_width_to_px``); a column with no width is 6 * base + 5 points.
MAC_PT_PER_CHAR = 6
DEFAULT_ROW_PT = 15

HEADER_ROW_PX = 29                    # a group header's row (22 pt): whole px on Windows
HEADER_ROW_PT = 22
_EPS = 1e-9


def pt_to_px(points: float) -> float:
    return points * 4 / 3


def px_to_pt(px: float) -> float:
    return px * 0.75


def _half_up(x: float) -> int:
    return math.floor(x + 0.5 + _EPS)


def _ceil(x: float) -> int:
    return math.ceil(x - _EPS)


def mac_col_points(width: float) -> int:
    """Whole points Excel for Mac gives a column with this ``width`` attribute:
    6 per character, to the nearest point (a half goes down), measured in Excel."""
    q = math.trunc(width * 256) / 256
    return max(0, math.ceil(MAC_PT_PER_CHAR * q - 0.5))


def file_width_to_px(width: float, flavour: str | None = None) -> float:
    """Pixels Excel shows for the ``width`` attribute of a column (ECMA-376
    18.3.1.13). That number is not "characters": it already includes the padding."""
    if _flavour(flavour) == MAC:
        return pt_to_px(mac_col_points(width))
    return float(math.trunc(((256 * width + math.trunc(128 / MDW)) / 256) * MDW))


def px_to_file_width(px: float, flavour: str | None = None) -> float:
    """The ``width`` to write into a file so that a column is at least ``px`` wide
    and (nearly) no wider; ``file_width_to_px`` of the result is the size it gets."""
    if _flavour(flavour) == MAC:
        points = max(0, _ceil(px_to_pt(px)))
        if points == 0:
            return 0.0
        # the smallest multiple of 1/256 that Excel rounds to exactly ``points``
        return ((256 * points - 128) // MAC_PT_PER_CHAR + 1) / 256
    px = _ceil(px)                  # whole pixels, never less than asked for
    chars = max(0.0, math.trunc((px - CELL_PADDING_PX) / MDW * 100 + 0.5) / 100)
    return math.trunc((chars * MDW + CELL_PADDING_PX) / MDW * 256) / 256


def default_col_px(base_chars: float | None = None, default_width: float | None = None,
                   flavour: str | None = None) -> float:
    """Width of the columns the sheet gives no width: ``defaultColWidth`` when the
    file has it, else the one of the base width."""
    if default_width:
        return file_width_to_px(default_width, flavour)
    base = DEFAULT_BASE_COL_CHARS if base_chars is None else base_chars
    if _flavour(flavour) == MAC:
        return pt_to_px(MAC_PT_PER_CHAR * base + 5)
    return float(math.ceil((base * MDW + CELL_PADDING_PX) / 8) * 8)


def row_pt_to_px(points: float, flavour: str | None = None) -> float:
    """The height Excel gives a row whose ``ht`` is ``points``. Windows: whole px.
    Mac: whole points (the px it rounds up to, then 3/4 of that, cut off)."""
    if _flavour(flavour) == MAC:
        return pt_to_px(math.trunc(_ceil(pt_to_px(points)) * 0.75 + _EPS))
    return float(_half_up(pt_to_px(points)))


def px_to_row_pt(px: float, flavour: str | None = None) -> float:
    """The ``ht`` to write so that a row is at least ``px`` high: whole px on
    Windows (3/4 pt each), whole points on the Mac."""
    if _flavour(flavour) == MAC:
        return float(max(0, _ceil(px_to_pt(px))))
    return px_to_pt(max(0, _ceil(px)))


def default_row_px(default_height: float | None = None, flavour: str | None = None) -> float:
    """Height of the rows the sheet gives no height."""
    return row_pt_to_px(DEFAULT_ROW_PT if not default_height else default_height, flavour)


def header_row_pt(flavour: str | None = None) -> float:
    """The ``ht`` of a group's header row (about 22 pt)."""
    return px_to_row_pt(HEADER_ROW_PX, flavour) if _flavour(flavour) == WINDOWS else float(HEADER_ROW_PT)


def emu(px: float) -> int:
    """px to EMU, rounded once, at the very end."""
    return int(round(px * EMU_PER_PX))


def _offsets(sizes: list[float], gap: float) -> list[float]:
    """Start of each item in a run of items separated by ``gap``."""
    if len(set(sizes)) <= 1:        # equal sizes: exact multiples, no rounding drift
        return [i * (sizes[0] + gap) for i in range(len(sizes) + 1)] if sizes else [0.0]
    out = [0.0]
    for size in sizes:
        out.append(out[-1] + size + gap)
    return out


class Axis:
    """Positions along the columns or the rows of a sheet: a default size plus
    the entries that differ from it. Indexes are 1-based."""

    def __init__(self, default: float, custom: dict[int, float] | None = None):
        self.default = default
        self.custom = dict(custom or {})
        self._sorted = sorted(self.custom)
        self._extra = []                # running sum of (size - default) up to each entry
        total = 0.0
        for index in self._sorted:
            total += self.custom[index] - default
            self._extra.append(total)

    def size(self, index: int) -> float:
        return self.custom.get(index, self.default)

    def offset(self, index: int) -> float:
        """Distance from the sheet's edge to the start of ``index``."""
        from bisect import bisect_left
        k = bisect_left(self._sorted, index)
        return (index - 1) * self.default + (self._extra[k - 1] if k else 0.0)

    def index_at(self, position: float) -> int:
        """The row or column that contains ``position``."""
        if position <= 0:
            return 1
        low, high = 1, max(2, int(position / max(self.default, 1e-6)) + len(self._sorted) + 2)
        while self.offset(high) <= position:        # custom sizes can be smaller than default
            high *= 2
        while low < high:                           # last index whose start is <= position
            mid = (low + high + 1) // 2
            if self.offset(mid) <= position:
                low = mid
            else:
                high = mid - 1
        return low


@dataclass
class SheetGeometry:
    """Sizes of a worksheet's own columns and rows, in px (hidden = 0). One
    reader (``read_geometry``) serves the writer and the preview."""
    default_col_px: float | None = None         # None: the flavour's own default
    default_row_px: float | None = None
    col_px_custom: dict[int, float] = field(default_factory=dict)
    row_px_custom: dict[int, float] = field(default_factory=dict)
    flavour: str = field(default_factory=excel_flavour)

    def __post_init__(self):
        if self.default_col_px is None:
            self.default_col_px = default_col_px(flavour=self.flavour)
        if self.default_row_px is None:
            self.default_row_px = default_row_px(flavour=self.flavour)

    def col_px(self, col: int) -> float:
        return self.col_px_custom.get(col, self.default_col_px)

    def row_px(self, row: int) -> float:
        return self.row_px_custom.get(row, self.default_row_px)


MAX_SHEET_COLS = 16384


def read_geometry(ws, flavour: str | None = None) -> SheetGeometry:
    """Column widths and row heights of an openpyxl worksheet, as Excel shows them."""
    flavour = _flavour(flavour)
    geo = SheetGeometry(flavour=flavour)
    fmt = ws.sheet_format
    if fmt is not None:
        geo.default_col_px = default_col_px(fmt.baseColWidth, fmt.defaultColWidth, flavour)
        if fmt.defaultRowHeight:
            geo.default_row_px = default_row_px(fmt.defaultRowHeight, flavour)
    for letter, dim in ws.column_dimensions.items():
        first = dim.min or column_index_from_string(letter)
        last = dim.max or first
        for col in range(first, min(last, MAX_SHEET_COLS) + 1):
            if dim.hidden:
                geo.col_px_custom[col] = 0.0
            elif dim.width is not None:
                geo.col_px_custom[col] = file_width_to_px(dim.width, flavour)
    for row, dim in ws.row_dimensions.items():
        if dim.hidden:
            geo.row_px_custom[row] = 0.0
        elif dim.height is not None:
            geo.row_px_custom[row] = row_pt_to_px(dim.height, flavour)
    return geo


@dataclass
class Anchor:
    """Where a picture is fixed in the file: the cell holding its top-left
    corner and the distance from that cell's corner (0 <= off < cell size)."""
    col: int
    row: int
    x_off: float
    y_off: float


def cell_at(axis: "Axis", position: float) -> tuple[int, float]:
    """(index, offset) of the cell of ``axis`` that holds ``position``, with
    0 <= offset < size of that cell. An offset within a hair of the cell's
    far edge belongs to the next cell: an EMU is all the file can tell apart."""
    index = axis.index_at(max(0.0, position))
    offset = max(0.0, position - axis.offset(index))
    while offset >= axis.size(index) - 1e-4:
        index, offset = index + 1, 0.0
    return index, offset


@dataclass
class Placement:
    path: str
    index: int              # 1-based order of the photo on the sheet
    col: int                # cell the photo's position is measured from
    row: int
    x_off: float            # px from that cell's corner (over cells: may run past the cell)
    y_off: float
    w: float                # shown size, px
    h: float
    in_cell: bool


@dataclass
class TextCell:
    col: int
    row: int
    text: str
    kind: str               # "toc_title" | "toc_link" | "header"
    link_row: int | None = None


@dataclass
class SheetPlan:
    start_col: int
    start_row: int
    images: list[Placement] = field(default_factory=list)
    texts: list[TextCell] = field(default_factory=list)
    row_heights_pt: dict[int, float] = field(default_factory=dict)
    col_widths_px: dict[int, float] = field(default_factory=dict)   # columns the plan sizes
    hidden_rows: tuple[int, int] | None = None      # collapsed contents rows (first, last)
    toc_entries: list[tuple[str, str]] = field(default_factory=list)   # (title, header cell)
    end_row: int = 1                                 # first free row after the layout
    flavour: str = field(default_factory=excel_flavour)

    # ── Geometry for drawing ──────────────────────────────────────────────
    def col_file_widths(self) -> dict[int, float]:
        """The ``width`` to write for each column the plan sizes."""
        return {col: px_to_file_width(px, self.flavour) for col, px in self.col_widths_px.items()}

    def col_px(self, col: int) -> float:
        px = self.col_widths_px.get(col)
        if px is None:
            return default_col_px(flavour=self.flavour)
        return file_width_to_px(px_to_file_width(px, self.flavour), self.flavour)

    def row_px(self, row: int) -> float:
        if self.hidden_rows and self.hidden_rows[0] <= row <= self.hidden_rows[1]:
            return 0.0
        points = self.row_heights_pt.get(row)
        return row_pt_to_px(points, self.flavour) if points is not None else default_row_px(flavour=self.flavour)

    def col_left(self, col: int) -> float:
        """Left edge of a column, px from the start column's left edge."""
        return sum(self.col_px(c) for c in range(self.start_col, col))

    def row_top(self, row: int) -> float:
        """Top edge of a row, px from the start row's top edge."""
        return sum(self.row_px(r) for r in range(self.start_row, row))

    def image_rect(self, p: Placement) -> tuple[float, float, float, float]:
        return self.col_left(p.col) + p.x_off, self.row_top(p.row) + p.y_off, p.w, p.h

    def axes(self, snapshot=None) -> tuple[Axis, Axis]:
        """(columns, rows) of the whole sheet with this plan applied: what the
        sheet already has (``snapshot``, a SheetGeometry or a SheetSnapshot),
        then the sizes the plan sets."""
        cols = dict(snapshot.col_px_custom) if snapshot is not None else {}
        rows = dict(snapshot.row_px_custom) if snapshot is not None else {}
        cols.update({c: file_width_to_px(w, self.flavour) for c, w in self.col_file_widths().items()})
        rows.update({r: row_pt_to_px(points, self.flavour) for r, points in self.row_heights_pt.items()})
        if self.hidden_rows:
            rows.update({r: 0.0 for r in range(self.hidden_rows[0], self.hidden_rows[1] + 1)})
        return (Axis(snapshot.default_col_px if snapshot is not None
                     else default_col_px(flavour=self.flavour), cols),
                Axis(snapshot.default_row_px if snapshot is not None
                     else default_row_px(flavour=self.flavour), rows))

    def anchors(self, snapshot=None) -> list[Anchor]:
        """The anchor of every photo, in the order of ``images``. The one place
        that turns the planned position into a cell and an offset inside it; the
        file is written from it and the preview is drawn from it."""
        cols, rows = self.axes(snapshot)
        out = []
        for p in self.images:
            if p.in_cell:
                out.append(Anchor(p.col, p.row, 0.0, 0.0))
                continue
            col, x_off = cell_at(cols, cols.offset(p.col) + p.x_off)
            row, y_off = cell_at(rows, rows.offset(p.row) + p.y_off)
            out.append(Anchor(col, row, x_off, y_off))
        return out

    def extent(self) -> tuple[float, float]:
        """Size of the laid-out area, px from the start cell's corner."""
        w = h = 0.0
        for p in self.images:
            x, y, pw, ph = self.image_rect(p)
            w, h = max(w, x + pw), max(h, y + ph)
        return w, max(h, self.row_top(self.end_row))


def display_size_cm(p: dict, img_w: int, img_h: int) -> tuple[float, float]:
    """Shown size of one photo for the Display settings."""
    w_cm, h_cm = p["display_w_cm"], p["display_h_cm"]
    mode = p.get("display_mode", 1)
    by_width = p.get("anchor_axis", "W") == "W"
    if mode == 0:                           # per image: its own proportions
        aw, ah = img_w, img_h
    elif mode == 1:                         # fixed ratio
        aw, ah = p.get("fixed_aspect", (4, 3))
    else:                                   # manual: both as given
        return w_cm, h_cm
    if aw > 0 and ah > 0:
        if by_width:
            h_cm = w_cm * (ah / aw)
        else:
            w_cm = h_cm * (aw / ah)
    return w_cm, h_cm


def plan_sheet(p: dict, image_size, row_height_px=None, flavour: str | None = None) -> SheetPlan:
    """Lay the photo groups out from the start cell.

    ``image_size(path)`` gives the pixel size of a photo as it is inserted
    (after crop). ``row_height_px(row)`` gives the height of existing sheet
    rows; default-height rows are assumed when it is omitted. ``flavour``: the
    Excel the sheet is laid out for (default: the system's).
    """
    flavour = _flavour(flavour)
    default_row = default_row_px(flavour=flavour)
    row_height_px = row_height_px or (lambda _row: default_row)
    start_col = column_index_from_string(p["start_col"])
    cols = max(1, int(p["grid_cols"]))
    use_groups = bool(p.get("use_groups"))
    in_cell = p["placement"] == "in_cell"
    gap_h = p.get("gap_h_cm", 0.5) * CM_TO_PX_96
    gap_v = p.get("gap_v_cm", 0.5) * CM_TO_PX_96
    groups = p["groups"]

    plan = SheetPlan(start_col=start_col, start_row=p["start_row"], flavour=flavour)
    current_row = p["start_row"]
    letter = get_column_letter(start_col)

    toc_start = None
    if use_groups and p.get("create_toc"):
        plan.texts.append(TextCell(start_col, current_row, "▸ Contents", "toc_title"))
        current_row += 1
        toc_start = current_row
        current_row += len(groups) + 1          # one row per group, then a blank row

    header_rows = []
    index = 0
    for group in groups:
        if use_groups:
            plan.texts.append(TextCell(start_col, current_row, group["title"], "header"))
            plan.row_heights_pt[current_row] = header_row_pt(flavour)
            plan.toc_entries.append((group["title"], f"{letter}{current_row}"))
            header_rows.append(current_row)
            current_row += 1

        sizes = []
        for path in group["images"]:
            iw, ih = image_size(path)
            w_cm, h_cm = display_size_cm(p, iw, ih)
            sizes.append((path, w_cm, h_cm))
        image_rows = math.ceil(len(sizes) / cols)

        if in_cell:
            for i, (path, w_cm, h_cm) in enumerate(sizes):
                col, row = start_col + i % cols, current_row + i // cols
                # A cell must hold the largest photo of its column / row.
                plan.col_widths_px[col] = max(plan.col_widths_px.get(col, 0), w_cm * CM_TO_PX_96)
                plan.row_heights_pt[row] = max(plan.row_heights_pt.get(row, 0),
                                               px_to_row_pt(h_cm * CM_TO_PX_96, flavour))
                index += 1
                plan.images.append(Placement(path, index, col, row, 0.0, 0.0,
                                             w_cm * CM_TO_PX_96, h_cm * CM_TO_PX_96, True))
            current_row += image_rows
        else:
            # Photos float over the cells: each row of photos is as tall as its
            # tallest photo, and each photo starts where the previous one ends.
            rows = [sizes[r * cols:(r + 1) * cols] for r in range(image_rows)]
            tops = _offsets([max(h for _p, _w, h in row) * CM_TO_PX_96 for row in rows], gap_v)
            for row_items, y in zip(rows, tops):
                lefts = _offsets([w * CM_TO_PX_96 for _p, w, _h in row_items], gap_h)
                for (path, w_cm, h_cm), x in zip(row_items, lefts):
                    index += 1
                    plan.images.append(Placement(path, index, start_col, current_row, x, y,
                                                 w_cm * CM_TO_PX_96, h_cm * CM_TO_PX_96, False))
            y = tops[-1]            # total height the photos take, gaps included
            # Skip the sheet rows the photos cover, plus one.
            covered, consumed = 0.0, 1
            while covered < y:
                covered += row_height_px(current_row + consumed - 1)
                consumed += 1
            current_row += consumed

        if use_groups:
            current_row += 1

    if toc_start is not None and header_rows:
        for i, (group, header_row) in enumerate(zip(groups, header_rows)):
            plan.texts.append(TextCell(start_col, toc_start + i, f"    {group['title']}",
                                       "toc_link", link_row=header_row))
        plan.hidden_rows = (toc_start, toc_start + len(groups) - 1)

    plan.end_row = current_row
    return plan
