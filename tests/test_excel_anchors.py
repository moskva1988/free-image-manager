"""Where the pictures of the "Over cells" mode really are in the written file.

Excel keeps an offset inside the cell of its anchor, so every picture must be
anchored at the cell that holds its top-left corner. The checks read the saved
.xlsx at XML level, with Excel's own rules (ECMA-376, Calibri 11 at 96 dpi), not
with the program's reader, and compare with what the plan and the preview say.
"""

import math
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import PurePosixPath

import openpyxl
import pytest
from PyQt5.QtCore import QObject, pyqtSignal

from app.core import imaging
from app.core.excel_writer import InsertWorker
from app.core.sheet_layout import (Axis, MDW, cell_at, file_width_to_px, plan_sheet,
                                   px_to_file_width)
from app.core.sheet_view import load_snapshot
from app.ui.grid_preview import GridPreview
from excel_cases import BASE, make_photos

EMU = 9525


# ── Excel's rules, read from the XML of the saved file ───────────────────────
def excel_col_px(width):
    """ECMA-376 18.3.1.13, written out here on its own (MDW 7)."""
    return math.trunc(((256 * width + math.trunc(128 / 7)) / 256) * 7)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _sheet_parts(path, sheet):
    z = zipfile.ZipFile(path)
    rels = lambda name: {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read(name))}
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rid = next(s.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
               for s in wb.iter() if _local(s.tag) == "sheet" and s.get("name") == sheet)
    target = rels("xl/_rels/workbook.xml.rels")[rid].lstrip("/")
    sheet_path = target if target.startswith("xl/") else f"xl/{target}"
    sheet_xml = ET.fromstring(z.read(sheet_path))
    drawing = None
    rel_name = f"{PurePosixPath(sheet_path).parent}/_rels/{PurePosixPath(sheet_path).name}.rels"
    if rel_name in z.namelist():
        for r in ET.fromstring(z.read(rel_name)):
            if r.get("Type", "").endswith("/drawing"):
                target = r.get("Target")
                drawing = target.lstrip("/") if target.startswith("/") else \
                    re.sub(r"[^/]+/\.\./", "", str(PurePosixPath(sheet_path).parent / target))
    drawing_xml = ET.fromstring(z.read(drawing)) if drawing else None
    return sheet_xml, drawing_xml


class XmlSheet:
    """Column widths and row heights of a saved sheet, by Excel's rules."""

    def __init__(self, sheet_xml):
        self.cols, self.rows = {}, {}
        self.default_col = 64
        self.default_row = 20.0
        for el in sheet_xml.iter():
            name = _local(el.tag)
            if name == "sheetFormatPr":
                if el.get("defaultColWidth"):
                    self.default_col = excel_col_px(float(el.get("defaultColWidth")))
                elif el.get("baseColWidth"):
                    self.default_col = math.ceil((int(el.get("baseColWidth")) * 7 + 5) / 8) * 8
                if el.get("defaultRowHeight"):
                    self.default_row = float(el.get("defaultRowHeight")) * 96 / 72
            elif name == "col":
                px = 0 if el.get("hidden") in ("1", "true") else excel_col_px(float(el.get("width")))
                for c in range(int(el.get("min")), int(el.get("max")) + 1):
                    self.cols[c] = px
            elif name == "row":
                if el.get("hidden") in ("1", "true"):
                    self.rows[int(el.get("r"))] = 0.0
                elif el.get("ht"):
                    self.rows[int(el.get("r"))] = float(el.get("ht")) * 96 / 72

    def col_size(self, c):
        return self.cols.get(c, self.default_col)

    def row_size(self, r):
        return self.rows.get(r, self.default_row)

    def col_left(self, c):
        return sum(self.col_size(i) for i in range(1, c))

    def row_top(self, r):
        return sum(self.row_size(i) for i in range(1, r))


def anchors_of(drawing_xml):
    """[(col, colOff, row, rowOff, cx, cy)] 1-based cells, px, in the file's order."""
    out = []
    for el in drawing_xml:
        if _local(el.tag) != "oneCellAnchor":
            continue
        marker = next(c for c in el if _local(c.tag) == "from")
        v = {_local(c.tag): int(c.text) for c in marker}
        ext = next(c for c in el if _local(c.tag) == "ext")
        out.append((v["col"] + 1, v["colOff"] / EMU, v["row"] + 1, v["rowOff"] / EMU,
                    int(ext.get("cx")) / EMU, int(ext.get("cy")) / EMU))
    return out


# ── Cases ────────────────────────────────────────────────────────────────────
def inserted_size(params):
    def size(path):
        w, h = imaging.image_size(path)
        l, t, r, b = imaging.crop_box(w, h, params["crop_ratio"])
        return r - l, b - t
    return size


@pytest.fixture(scope="module")
def photos(tmp_path_factory):
    return make_photos(tmp_path_factory.mktemp("anchor_photos"))


def params_of(photos, save_path, excel_path=None, **extra):
    p = dict(BASE, excel_path=excel_path, sheet_new=excel_path is None, save_path=str(save_path),
             groups=[{"title": "All", "images": list(photos)}])
    if excel_path:
        p["sheet_name"] = "Sheet"
    p.update(extra)
    return p


def narrow_book(path):
    """The owner's case 2: ~40 narrow columns (file width 2.71), short rows (9.75 pt)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet"
    for c in range(1, 41):
        ws.column_dimensions[openpyxl.utils.get_column_letter(c)].width = 2.7109375
    for r in range(1, 121):
        ws.row_dimensions[r].height = 9.75
    ws["A1"] = "Inspection"
    wb.save(path)


def mixed_book(path):
    """The owner's case 1: mixed widths, a hidden column and row, own defaults."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet"
    ws.sheet_format.defaultColWidth = 10.7109375
    ws.sheet_format.defaultRowHeight = 12.75
    ws.sheet_format.customHeight = True
    for letter, width in (("A", 3.7109375), ("B", 20.7109375), ("D", 12.140625), ("F", 30.5),
                          ("G", 5.28515625), ("I", 41.7109375)):
        ws.column_dimensions[letter].width = width
    ws.column_dimensions["E"].width = 17.0
    ws.column_dimensions["E"].hidden = True
    for r, h in ((3, 30.0), (10, 18.75), (27, 24.0), (30, 9.75)):
        ws.row_dimensions[r].height = h
    ws.row_dimensions[28].hidden = True
    ws.row_dimensions[33].height = 40.5
    ws["B2"] = "Report"
    wb.save(path)


CASES = {
    # name: (book builder or None, settings)
    "new_3_cols": (None, dict(grid_cols=3)),
    "new_4_cols_two_rows": (None, dict(grid_cols=4, display_w_cm=5.0)),
    "new_4_cols_per_image": (None, dict(grid_cols=4, display_mode=0, display_w_cm=4.0)),
    "new_groups_headers_toc": (None, dict(grid_cols=3, use_groups=True, create_toc=True,
                                          start_col="C", start_row=4)),
    "narrow_cols_short_rows": (narrow_book, dict(grid_cols=4, display_w_cm=10.0, start_row=27)),
    "mixed_hidden_own_defaults": (mixed_book, dict(grid_cols=4, display_w_cm=9.0,
                                                   start_col="B", start_row=26)),
    "mixed_groups_headers": (mixed_book, dict(grid_cols=4, display_w_cm=4.0, use_groups=True,
                                              create_toc=True, start_col="B", start_row=20)),
}


def build(name, photos, tmp_path):
    maker, extra = CASES[name]
    source = None
    if maker is not None:
        source = tmp_path / "in.xlsx"
        maker(source)
    params = params_of(photos, tmp_path / "out.xlsx", excel_path=str(source) if source else None, **extra)
    if params["use_groups"]:
        params["groups"] = [{"title": "Deck", "images": photos[:4]},
                            {"title": "Engine room", "images": photos[4:]}]
    return params, source


def run_case(params, photos_count):
    InsertWorker(params)._do_insert()
    sheet_xml, drawing_xml = _sheet_parts(params["save_path"], params["sheet_name"])
    return XmlSheet(sheet_xml), anchors_of(drawing_xml)[-photos_count:]


@pytest.fixture(scope="module")
def qt_app(qt_application):
    yield qt_application


@pytest.mark.parametrize("name", sorted(CASES))
def test_every_offset_lies_inside_its_cell_and_lands_on_the_plan(name, photos, tmp_path, qt_app):
    params, source = build(name, photos, tmp_path)
    rows = load_snapshot(str(source), "Sheet").row_px if source else None     # as the window plans it
    plan = plan_sheet(params, inserted_size(params), rows)
    sheet, written = run_case(params, len(plan.images))
    assert len(written) == len(plan.images) >= 7
    for place, (col, x_off, row, y_off, cx, cy) in zip(plan.images, written):
        assert 0 <= x_off < sheet.col_size(col), (name, place.index, col, x_off)
        assert 0 <= y_off < sheet.row_size(row), (name, place.index, row, y_off)
        # the corner is where the plan puts it, by the saved sheet's own sizes
        want_x = sheet.col_left(place.col) + place.x_off
        want_y = sheet.row_top(place.row) + place.y_off
        assert sheet.col_left(col) + x_off == pytest.approx(want_x, abs=1.0)
        assert sheet.row_top(row) + y_off == pytest.approx(want_y, abs=1.0)
        assert (cx, cy) == (pytest.approx(place.w, abs=1), pytest.approx(place.h, abs=1))


@pytest.mark.parametrize("name", sorted(CASES))
def test_preview_draws_where_the_file_puts_the_pictures(name, photos, tmp_path, qt_app):
    params, source = build(name, photos, tmp_path)
    snapshot = load_snapshot(str(source), "Sheet") if source else None
    plan = plan_sheet(params, inserted_size(params), snapshot.row_px if snapshot else None)
    sheet, written = run_case(params, len(plan.images))

    class Thumbs(QObject):
        ready = pyqtSignal(str)

        def pixmap(self, _path):
            return None

    view = GridPreview(Thumbs())
    view.set_snapshot(snapshot)
    view.set_plan(plan, None)
    for place, (col, x_off, row, y_off, cx, cy) in zip(plan.images, written):
        x, y, w, h = view._photo_sheet_rect(place)
        assert x == pytest.approx(sheet.col_left(col) + x_off, abs=1.0), (name, place.index)
        assert y == pytest.approx(sheet.row_top(row) + y_off, abs=1.0), (name, place.index)
        assert (w, h) == (pytest.approx(cx, abs=1), pytest.approx(cy, abs=1))
    # the rows window of the info line holds the photos, and the next row is free
    last_bottom = max(sheet.row_top(p.row) + p.y_off + p.h for p in plan.images)
    assert last_bottom <= sheet.row_top(plan.end_row) + 1.0
    assert plan.start_row <= plan.end_row - 1


def test_owner_case_2_pictures_are_spread_over_the_sheet_not_piled_up(photos, tmp_path, qt_app):
    params, _ = build("narrow_cols_short_rows", photos, tmp_path)
    plan = plan_sheet(params, inserted_size(params))
    _sheet, written = run_case(params, len(plan.images))
    assert len({(c, r) for c, _x, r, _y, _w, _h in written}) == len(written)
    assert max(c for c, *_ in written) > 40         # the row of 4 runs on past the narrow columns
    assert all(row >= 27 for _c, _x, row, _y, _w, _h in written)


def test_second_batch_into_a_sheet_that_has_pictures(photos, tmp_path, qt_app):
    first = tmp_path / "first.xlsx"
    InsertWorker(params_of(photos[:4], first, grid_cols=2))._do_insert()
    second = tmp_path / "second.xlsx"
    params = params_of(photos[4:], second, excel_path=str(first), grid_cols=3, start_row=30,
                       sheet_name="Photos")
    plan = plan_sheet(params, inserted_size(params), load_snapshot(str(first), "Photos").row_px)
    InsertWorker(params)._do_insert()
    sheet_xml, drawing_xml = _sheet_parts(second, "Photos")
    sheet = XmlSheet(sheet_xml)
    written = anchors_of(drawing_xml)
    assert len(written) == 4 + len(plan.images)
    for col, x_off, row, y_off, _cx, _cy in written:                  # the old ones stay valid
        assert 0 <= x_off < sheet.col_size(col) and 0 <= y_off < sheet.row_size(row)
    for place, (col, x_off, row, y_off, _cx, _cy) in zip(plan.images, written[4:]):
        assert sheet.col_left(col) + x_off == pytest.approx(sheet.col_left(place.col) + place.x_off, abs=1.0)
        assert sheet.row_top(row) + y_off == pytest.approx(sheet.row_top(place.row) + place.y_off, abs=1.0)
        assert row >= 30
    # pictures taken out of the sheet and a new batch put in at the same time
    third = tmp_path / "third.xlsx"
    params = params_of(photos[:2], third, excel_path=str(second), sheet_name="Photos", sheet_new=False,
                       remove_images=[0, 1], start_row=60)
    InsertWorker(params)._do_insert()
    _x, drawing = _sheet_parts(third, "Photos")
    assert len(anchors_of(drawing)) == 4 + 3 - 2 + 2


def test_in_cell_pictures_sit_at_the_cell_corner(photos, tmp_path, qt_app):
    params = params_of(photos, tmp_path / "in_cell.xlsx", placement="in_cell", grid_cols=3, start_col="B",
                       start_row=5)
    plan = plan_sheet(params, inserted_size(params))
    sheet, written = run_case(params, len(plan.images))
    for place, (col, x_off, row, y_off, cx, cy) in zip(plan.images, written):
        assert (col, row, x_off, y_off) == (place.col, place.row, 0, 0)
        assert sheet.col_size(col) >= cx - 1 and sheet.row_size(row) >= cy - 1   # the photo fits its cell


# ── Widths ───────────────────────────────────────────────────────────────────
def test_pixel_width_round_trip():
    """px -> the width we write -> px by Excel's rule: the same px, for every
    width from 5 px up. Below that Excel's padding alone is 5 px, the least a column
    we write can have."""
    for px in range(1, 601):
        shown = excel_col_px(px_to_file_width(px))
        assert shown == (px if px >= 5 else 5), (px, px_to_file_width(px), shown)
        assert file_width_to_px(px_to_file_width(px)) == shown


def test_widths_read_from_files_by_excels_rule():
    assert MDW == 7
    assert file_width_to_px(2.7109375) == 19 and file_width_to_px(2.71) == 19
    assert file_width_to_px(9.140625) == 64 and file_width_to_px(10.7109375) == 75
    assert file_width_to_px(30) == 210 and file_width_to_px(13) == 91
    assert file_width_to_px(0) == 0


def test_default_column_is_64_px_and_geometry_follows_the_sheets_own_defaults(tmp_path):
    from app.core.sheet_layout import default_col_px, read_geometry
    wb = openpyxl.Workbook()
    ws = wb.active
    geo = read_geometry(ws)
    assert (geo.default_col_px, geo.default_row_px) == (64, 20) and default_col_px() == 64
    ws.sheet_format.defaultColWidth, ws.sheet_format.defaultRowHeight = 10.7109375, 12.75
    ws.column_dimensions["B"].width = 2.7109375
    ws.column_dimensions["C"].hidden = True
    ws.row_dimensions[4].height = 9.75
    ws.row_dimensions[5].hidden = True
    geo = read_geometry(ws)
    assert (geo.default_col_px, geo.default_row_px) == (75, 17)
    assert (geo.col_px(2), geo.col_px(3), geo.col_px(4)) == (19, 0, 75)
    assert (geo.row_px(4), geo.row_px(5), geo.row_px(6)) == (13, 0, 17)


def test_cell_at_keeps_offsets_inside_cells():
    axis = Axis(64.0, {2: 19.0, 3: 0.0, 4: 100.0})
    for pos in (0, 63.99999, 64, 70, 82.9, 83, 83.00001, 150, 183, 1000):
        index, off = cell_at(axis, pos)
        assert 0 <= off < axis.size(index) and axis.offset(index) + off == pytest.approx(pos, abs=1e-3)
    assert cell_at(axis, 83.0) == (4, 0.0)            # the hidden column 3 never holds a corner
