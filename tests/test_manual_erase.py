"""Erasing a date: the place is always marked by the person; nothing is searched for."""

import numpy as np
from PIL import Image
from PyQt5.QtCore import QEvent, QSettings

import app.ui.main_window as mw
from app.core import imaging, stamp_eraser as se
from stamp_cases import ORANGE, stamped, surface
import test_preview_zoom as z
from test_preview_zoom import ORG, drag, make_photo, mouse, open_photo, settle

win = z.win                                 # the same window fixture

DATE_AREA = (1150, 1080, 1570, 1180)        # around the date of make_photo's 1600x1200 photo


def orange(img):
    return int((se._similar(np.asarray(img.convert("RGB")), ORANGE, 45) > 0).sum())


def mark_by_hand(tab, box, size=(1600, 1200)):
    """Select area, then drag over ``box`` (photo px) the way a person does."""
    pv = tab.preview
    tab.btn_select_area.setChecked(True)
    settle(tab)
    drag(pv, pv._from_photo(box[0], box[1]), pv._from_photo(box[2], box[3]))
    settle(tab)


def test_switching_it_on_starts_no_search(win):
    path = make_photo(win.tmp, "a.jpg")
    tab = open_photo(win, path)
    se.clear_cache()
    asked = tab.seen["asked"]
    tab.cb_erase.setChecked(True)
    settle(tab)
    assert tab.seen["asked"] == asked + 1                       # one preview render, as for any setting
    assert tab._worker is None and not hasattr(tab, "_check_worker") and not hasattr(tab, "btn_check_all")
    assert not se._cache                                        # the eraser was not even asked
    assert tab.preview._areas == [] and tab._preview_meta["areas"] == []
    assert "No area is selected" in tab.lbl_erase_status.text()
    assert orange(Image.open(path)) > 0


def test_without_an_area_a_file_is_the_same_as_with_the_setting_off(win):
    path = make_photo(win.tmp, "a.jpg")
    out = win.tmp / "out"
    out.mkdir()
    tab = open_photo(win, path)
    tab.cb_erase.setChecked(True)
    on = imaging.process_file(path, out / "on.png", dict(tab.build_config(), out_format="png"))
    tab.cb_erase.setChecked(False)
    imaging.process_file(path, out / "off.png", dict(tab.build_config(), out_format="png"))
    assert on["erased"] == 0
    assert np.array_equal(np.asarray(Image.open(out / "on.png")), np.asarray(Image.open(out / "off.png")))


def test_a_date_marked_by_hand_is_erased_in_the_preview_and_in_the_file(win):
    out = win.tmp / "out"
    out.mkdir()
    path = make_photo(win.tmp, "a.jpg")
    tab = open_photo(win, path)
    tab.cb_erase.setChecked(True)
    mark_by_hand(tab, DATE_AREA)
    assert len(tab._erase_rects[path]) == 1 and not tab.btn_select_area.isChecked()
    assert [a["kind"] for a in tab.preview._areas] == ["manual"]
    assert "1 area on this photo will be erased" in tab.lbl_erase_status.text()
    shown = tab.preview._pixmap.toImage()
    ptr = shown.convertToFormat(shown.Format_RGB888)
    arr = np.frombuffer(ptr.constBits().asstring(ptr.byteCount()), np.uint8).reshape(ptr.height(), ptr.bytesPerLine())
    arr = arr[:, :ptr.width() * 3].reshape(ptr.height(), ptr.width(), 3)
    assert (se._similar(arr, ORANGE, 45) > 0).sum() == 0        # the date is gone in the picture on screen
    imaging.process_file(path, out / "out.jpg", tab.build_config())
    assert orange(Image.open(out / "out.jpg")) == 0
    # Reset drops the area again
    tab._reset_areas()
    settle(tab)
    assert tab.preview._areas == [] and not tab._erase_rects.get(path)


def test_the_same_areas_on_every_photo_follow_the_relative_position(win):
    out = win.tmp / "out"
    out.mkdir()
    a = make_photo(win.tmp, "a.jpg")
    b_img = stamped(surface(800, 600, seed=5), margin=(20, 18))[0]
    b = str(win.tmp / "b.jpg")
    b_img.save(b, quality=92)
    c_img = stamped(surface(1200, 1600, seed=6))[0]             # an upright photo
    c = str(win.tmp / "c.jpg")
    c_img.save(c, quality=92)
    win.library.add([b, c])
    tab = open_photo(win, a)
    tab.cb_erase.setChecked(True)
    tab.cb_erase_shared.setChecked(True)
    mark_by_hand(tab, DATE_AREA)
    assert len(tab._erase_shared) == 1 and not tab._erase_rects
    frac = tab._erase_shared[0]["box"]

    for path, (w, h) in ((b, (800, 600)), (c, (1200, 1600))):
        tab.grid.select_path(path)
        settle(tab)
        areas = tab.preview._areas
        assert [x["kind"] for x in areas] == ["shared"], path
        want = se.expected_box({"box": frac}, w, h)             # the same share of width and height
        l, t, r, bt = areas[0]["box"]               # the glyphs inside it, or all of it
        assert l >= want[0] - 1 and t >= want[1] - 1 and r <= want[2] + 1 and bt <= want[3] + 1
    # processed: the date on the small photo is gone
    imaging.process_file(b, out / "b.jpg", tab.build_config())
    assert orange(b_img) > 0 and orange(Image.open(out / "b.jpg")) == 0

    # the cross on a photo keeps the place there and only there
    tab.grid.select_path(b)
    settle(tab)
    pv = tab.preview
    mouse(pv, QEvent.MouseButtonPress, pv._button_rect(pv._frames()[0][1]).center())
    settle(tab)
    assert pv._areas == [] and tab._erase_shared_off[b] == {0}
    imaging.process_file(b, out / "b2.jpg", tab.build_config())
    assert orange(Image.open(out / "b2.jpg")) > 0          # left untouched
    tab.grid.select_path(a)
    settle(tab)
    assert [x["kind"] for x in tab.preview._areas] == ["shared"]       # still on the other photo
    tab.grid.select_path(b)
    settle(tab)
    tab._reset_areas()                                          # Reset brings the shared place back
    settle(tab)
    assert [x["kind"] for x in tab.preview._areas] == ["shared"]


def test_old_settings_do_not_break_start_up(qt_application, monkeypatch):
    monkeypatch.setattr(mw, "SETTINGS_ORG", ORG)
    st = QSettings(ORG, ORG)
    st.clear()
    for key in ("photos/erase_tolerance", "photos/erase_auto", "erase/sensitivity", "photos/erase_shared"):
        st.setValue(key, 55)
    w = mw.MainWindow()
    try:
        w._offer_timer.stop()
        assert w.photos_tab.slider_erase_tol.value() == se.DEFAULT_TOLERANCE
        # a configuration written by an older version is read without trouble
        assert se.find_and_fill("x.jpg", {"auto": True, "tolerance": 55, "excluded": {"x.jpg": [(1, 2)]}}, None) == []
    finally:
        w.photos_tab.shutdown()
        w.close()
        QSettings(ORG, ORG).clear()
