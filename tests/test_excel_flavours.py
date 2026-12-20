"""The two models of an Excel sheet: Excel for Windows (whole px) and Excel for Mac
(whole points). The Mac numbers are what Excel for Mac itself reported."""

import math

import openpyxl
import pytest

from app.core import sheet_layout
from app.core.sheet_layout import (default_col_px, default_row_px, file_width_to_px,
                                   header_row_pt, px_to_file_width, px_to_row_pt, read_geometry,
                                   row_pt_to_px, system_flavour)

# file width -> points used by Excel for Mac
MAC_COLUMNS = {
    0.0833: 0, 0.42: 3, 0.5: 3, 1: 6, 2: 12, 2.7109375: 16, 3.5: 21, 4.4167: 26, 5: 30, 7.0833: 42,
    7.25: 43, 8.43: 51, 9.140625: 55, 10: 60, 10.7109375: 64, 12.7109375: 76, 13.7109375: 82, 15: 90,
    20: 120, 30: 180, 50: 300, 100: 600, 255: 1530,
}
# row height in the file (pt) -> points used
MAC_ROWS = {
    0.75: 0, 9.75: 9, 11.25: 11, 12.75: 12, 13.5: 13, 14.25: 14, 15: 15, 15.6: 15, 15.75: 15, 16.5: 16,
    18.75: 18, 19.9: 20, 20.25: 20, 22: 22, 30: 30, 45: 45, 409: 409,
}


def test_the_flavour_follows_the_system():
    assert [system_flavour(p) for p in ("darwin", "win32", "linux", "cygwin")] == \
        ["mac", "windows", "windows", "windows"]


def test_excel_flavour_is_the_one_choice_everything_follows(flavour):
    assert sheet_layout.excel_flavour() == flavour
    assert default_col_px() == (70 + 2 / 3 if flavour == "mac" else 64)
    assert read_geometry(openpyxl.Workbook().active).flavour == flavour


@pytest.mark.parametrize("width,points", sorted(MAC_COLUMNS.items()))
def test_mac_column_widths(width, points):
    assert file_width_to_px(width, "mac") == pytest.approx(points * 4 / 3)


@pytest.mark.parametrize("height,points", sorted(MAC_ROWS.items()))
def test_mac_row_heights(height, points):
    assert row_pt_to_px(height, "mac") == pytest.approx(points * 4 / 3)


def test_mac_defaults():
    assert default_col_px(flavour="mac") == pytest.approx(53 * 4 / 3)
    assert default_col_px(8, flavour="mac") == pytest.approx(53 * 4 / 3)
    assert default_col_px(10, flavour="mac") == pytest.approx(65 * 4 / 3)
    assert default_col_px(8, 10.7109375, "mac") == pytest.approx(64 * 4 / 3)
    assert default_row_px(flavour="mac") == pytest.approx(20)             # no height: 15 pt
    assert default_row_px(12.75, "mac") == pytest.approx(16)              # 12 pt
    ws = openpyxl.Workbook().active
    ws.column_dimensions["B"].hidden = True
    ws.row_dimensions[3].hidden = True
    ws.column_dimensions["C"].width = 8.43
    ws.row_dimensions[4].height = 12.75
    geo = read_geometry(ws, "mac")
    assert (geo.col_px(1), geo.col_px(2), geo.col_px(3)) == pytest.approx((53 * 4 / 3, 0, 51 * 4 / 3))
    assert (geo.row_px(1), geo.row_px(3), geo.row_px(4)) == pytest.approx((20, 0, 16))


def test_windows_known_values():
    assert default_col_px(flavour="windows") == 64 and default_col_px(8, flavour="windows") == 64
    assert default_col_px(10, flavour="windows") == 80          # ceil((70 + 5) / 8) * 8
    assert file_width_to_px(9.140625, "windows") == 64
    assert file_width_to_px(2.7109375, "windows") == 19
    assert file_width_to_px(30, "windows") == 210
    assert file_width_to_px(10.7109375, "windows") == 75
    for points, px in ((15, 20), (12.75, 17), (22, 29), (15.6, 21), (9.75, 13), (30, 40), (0.75, 1)):
        assert row_pt_to_px(points, "windows") == px
    assert default_row_px(flavour="windows") == 20 and default_row_px(12.75, "windows") == 17
    ws = openpyxl.Workbook().active
    ws.row_dimensions[2].height = 22
    ws.row_dimensions[3].hidden = True
    geo = read_geometry(ws, "windows")
    assert (geo.row_px(1), geo.row_px(2), geo.row_px(3)) == (20, 29, 0)


def test_mac_width_round_trip_for_every_pixel_size():
    """A column that must be at least P px wide gets ceil(P * 0.75) points, by the smallest width."""
    for px in range(1, 601):
        points = math.ceil(px * 0.75 - 1e-9)
        width = px_to_file_width(px, "mac")
        assert width * 256 == int(width * 256)                      # a multiple of 1/256
        assert file_width_to_px(width, "mac") == pytest.approx(points * 4 / 3), px
        assert file_width_to_px(width, "mac") >= px - 1e-9
        assert file_width_to_px(width - 1 / 256, "mac") < points * 4 / 3 - 1e-9, px   # the smallest one


def test_windows_width_round_trip_for_every_pixel_size():
    for px in range(1, 601):
        shown = file_width_to_px(px_to_file_width(px, "windows"), "windows")
        assert shown == (px if px >= 5 else 5), (px, shown)         # 5 px of padding is the least
    assert file_width_to_px(px_to_file_width(226.2, "windows"), "windows") == 227   # never narrower


def test_row_height_round_trips():
    for px in range(1, 601):
        mac_pt = px_to_row_pt(px, "mac")
        assert mac_pt == math.ceil(px * 0.75 - 1e-9) and mac_pt == int(mac_pt)
        assert row_pt_to_px(mac_pt, "mac") >= px - 1e-9            # a whole-point row is not smaller
        assert row_pt_to_px(mac_pt, "mac") <= px + 4 / 3 + 1e-9
        win_pt = px_to_row_pt(px, "windows")
        assert win_pt == px * 0.75
        assert row_pt_to_px(win_pt, "windows") == px
    assert px_to_row_pt(226.77, "windows") == 227 * 0.75 and px_to_row_pt(226.77, "mac") == 171


def test_header_rows_are_whole_units_in_both_flavours():
    assert header_row_pt("mac") == 22
    assert row_pt_to_px(header_row_pt("windows"), "windows") == 29
    assert row_pt_to_px(header_row_pt("mac"), "mac") == pytest.approx(22 * 4 / 3)


def test_unknown_flavour_is_refused():
    with pytest.raises(ValueError):
        file_width_to_px(8, "linux")
