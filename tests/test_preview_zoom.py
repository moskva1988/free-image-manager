"""Zoom in the three previews: the photo preview (Photos tab), the sheet and the page."""

import time

import pytest
from PyQt5.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PyQt5.QtGui import QMouseEvent, QNativeGestureEvent, QWheelEvent
from PyQt5.QtWidgets import QApplication

import app.ui.main_window as mw
from stamp_cases import stamped, surface

ORG = "FreeImageManagerTests"


@pytest.fixture
def win(qt_application, monkeypatch, tmp_path):
    monkeypatch.setattr(mw, "SETTINGS_ORG", ORG)          # never the person's own settings
    QSettings(ORG, ORG).clear()
    w = mw.MainWindow()
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.resize(1400, 900)
    w._offer_timer.stop()
    w.show()
    w.tmp = tmp_path
    # which render was asked for last and which has come back, to know when things are still
    t = w.photos_tab
    t.seen = {"asked": 0, "back": 0}
    ask = t._renderer.request

    def request(token, *a, **k):
        t.seen["asked"] = token
        ask(token, *a, **k)
    t._renderer.request = request
    t._renderer.rendered.connect(lambda token, *_: t.seen.__setitem__("back", max(t.seen["back"], token)))
    t._renderer.failed.connect(lambda token, _m: t.seen.__setitem__("back", max(t.seen["back"], token)))
    yield w
    w.photos_tab.shutdown()
    w.close()
    QSettings(ORG, ORG).clear()


def pump(sec=0.05):
    end = time.time() + sec
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def settle(tab, limit=30):
    """Until the preview has been asked for, drawn and nothing more is waiting."""
    pump(0.15)
    end = time.time() + limit
    while time.time() < end:
        QApplication.processEvents()
        busy = (tab._preview_timer.isActive() or tab._sharp_timer.isActive()
                or tab.seen["back"] < tab.seen["asked"])
        if not busy:
            break
        time.sleep(0.01)
    pump(0.1)


def make_photo(folder, name, size=(1600, 1200), date=True):
    base = surface(*size)
    img = stamped(base)[0] if date else base
    path = folder / name
    img.save(path, quality=92)
    return str(path)


def mark_the_date(tab, path):
    """Mark the printed date of make_photo's 1600x1200 photo, as a person would by hand."""
    from app.core import stamp_eraser
    tab._erase_rects.setdefault(path, []).append(stamp_eraser.rect_ref((1150, 1080, 1570, 1180), 1600, 1200))
    tab._schedule_preview()
    settle(tab)


def open_photo(win, path):
    tab = win.photos_tab
    win.library.add([path])
    pump(0.3)
    tab.grid.select_path(path)
    tab._render_preview()
    settle(tab)
    return tab


def wheel(widget, pos, angle, modifiers=Qt.ControlModifier, pixels=QPoint(0, 0)):
    pos = QPointF(pos)
    QApplication.sendEvent(widget, QWheelEvent(pos, QPointF(widget.mapToGlobal(pos.toPoint())), pixels,
                                               QPoint(0, angle), Qt.NoButton, modifiers, Qt.NoScrollPhase, False))


def mouse(widget, kind, pos, button=Qt.LeftButton, buttons=None):
    pos = QPointF(pos)
    held = button if buttons is None else buttons
    QApplication.sendEvent(widget, QMouseEvent(kind, pos, button, held, Qt.NoModifier))


def drag(widget, a, b, button=Qt.LeftButton):
    mouse(widget, QEvent.MouseButtonPress, a, button)
    mouse(widget, QEvent.MouseMove, QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2), Qt.NoButton, button)
    mouse(widget, QEvent.MouseMove, b, Qt.NoButton, button)
    mouse(widget, QEvent.MouseButtonRelease, b, button, Qt.NoButton)


def pinch(widget, pos, value):
    p = QPointF(pos)
    QApplication.sendEvent(widget, QNativeGestureEvent(Qt.ZoomNativeGesture, p, p, widget.mapToGlobal(p.toPoint()),
                                                       value, 0, 0))


# ── Photos tab ────────────────────────────────────────────────────────────────
def test_zoom_in_out_and_back_to_fit(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    assert pv.is_fit() and tab.btn_zoom_fit.text() == "Fit"
    assert not tab.btn_zoom_out.isEnabled() and tab.btn_zoom_in.isEnabled()
    tab.btn_zoom_in.click()
    assert not pv.is_fit() and pv.percent() in pv.LADDER
    assert tab.btn_zoom_fit.text() == f"{pv.percent()}%"
    tab.btn_zoom_out.click()
    assert pv.is_fit()                              # one step out of the first step is Fit again
    for _ in range(40):
        tab.btn_zoom_in.click()
    assert pv.percent() == 800 and not tab.btn_zoom_in.isEnabled()
    tab.btn_zoom_fit.click()
    assert pv.is_fit() and tab.btn_zoom_fit.text() == "Fit"


def test_buttons_and_notches_follow_the_ladder_of_round_levels(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    fit_pct = pv.scale() * pv.devicePixelRatioF() * 100
    first = next(v for v in pv.LADDER if v > fit_pct)
    second = pv.LADDER[pv.LADDER.index(first) + 1]
    tab.btn_zoom_in.click()
    assert pv.percent() == first and tab.btn_zoom_fit.text() == f"{first}%"
    tab.btn_zoom_in.click()
    assert pv.percent() == second
    tab.btn_zoom_out.click()
    assert pv.percent() == first
    tab.btn_zoom_out.click()
    assert pv.is_fit() and tab.btn_zoom_fit.text() == "Fit"
    seen = []
    for _ in range(20):                              # the whole way up: only ladder levels, 800 at the top
        pv.zoom_in()
        seen.append(pv.percent())
    assert set(seen) <= set(pv.LADDER) and seen[-1] == 800 and not tab.btn_zoom_in.isEnabled()
    # a wheel notch is one level too
    wheel(pv, QPointF(pv.width() / 2, pv.height() / 2), -120)
    assert pv.percent() == 600
    # from an in-between value (a pinch) the button goes to the nearest level in its direction
    pv.zoom_to(1.8 / pv.devicePixelRatioF())         # 180 %
    assert pv.percent() == 180
    pv.zoom_in()
    assert pv.percent() == 200
    pv.zoom_to(1.8 / pv.devicePixelRatioF())
    pv.zoom_out()
    assert pv.percent() == 150


def test_percent_is_screen_pixels_per_photo_pixel(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    for _ in range(40):
        pv.zoom_in()
    pv.zoom_by(1 / 3)                               # 800 % -> about 267 %
    assert pv.percent() == round(pv.scale() * pv.devicePixelRatioF() * 100)
    # one photo pixel is that many screen pixels
    a = pv._from_photo(100, 100)
    b = pv._from_photo(200, 100)
    assert (b.x() - a.x()) / 100 == pytest.approx(pv.scale())


def test_ctrl_wheel_zooms_around_the_pointer(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    r = pv._img_rect
    at = QPointF(r.x() + r.width() * 0.5, r.y() + r.height() * 0.5)       # the middle of the photo (off-centre points
    # cannot stay while the photo is still hardly wider than the view)
    before = pv._to_photo(at)
    wheel(pv, at, 120 * 4)
    assert not pv.is_fit()
    after = pv._to_photo(at)
    assert after[0] == pytest.approx(before[0], abs=1.5) and after[1] == pytest.approx(before[1], abs=1.5)
    wheel(pv, at, -120 * 10)
    assert pv.is_fit()


def test_pinch_zooms(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    pinch(pv, QPointF(pv.width() / 2, pv.height() / 2), 0.5)
    assert not pv.is_fit()
    z = pv.scale()
    pinch(pv, QPointF(pv.width() / 2, pv.height() / 2), -0.5)
    assert pv.scale() < z


def test_plain_wheel_and_drag_pan_only_when_zoomed(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    c = QPointF(pv.width() / 2, pv.height() / 2)
    wheel(pv, c, -120, Qt.NoModifier)
    assert pv.is_fit()                              # nothing to move at Fit
    for _ in range(6):
        pv.zoom_in()
    start = pv._centre
    wheel(pv, c, -120, Qt.NoModifier)               # a notch down: the picture moves up
    assert pv._centre[1] > start[1] and pv._centre[0] == pytest.approx(start[0])
    now = pv._centre
    drag(pv, c, c + QPointF(40, 30))                # drag right/down: the picture follows
    assert pv._centre[0] < now[0] and pv._centre[1] < now[1]
    now = pv._centre
    drag(pv, c, c - QPointF(40, 30), Qt.MiddleButton)
    assert pv._centre[0] > now[0] and pv._centre[1] > now[1]


def test_the_picture_cannot_be_pushed_out_of_view(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    for _ in range(8):
        pv.zoom_in()
    for _ in range(50):
        pv.pan_by(-500, -500)
    r = pv._img_rect
    assert r.right() == pytest.approx(pv.width()) and r.bottom() == pytest.approx(pv.height())
    pv.pan_by(10 ** 6, 10 ** 6)
    assert pv._img_rect.left() == pytest.approx(0) and pv._img_rect.top() == pytest.approx(0)


def test_left_drag_selects_when_selecting_and_does_not_pan(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    for _ in range(6):
        pv.zoom_in()
    tab.cb_erase.setChecked(True)
    tab.btn_select_area.setChecked(True)
    settle(tab)
    got, centre = [], pv._centre
    pv.rect_drawn.connect(lambda *r: got.append(r))
    c = QPointF(pv.width() / 2, pv.height() / 2)
    drag(pv, c, c + QPointF(60, 40))
    assert pv._centre == centre and len(got) == 1


def test_a_selected_area_is_the_same_photo_pixels_at_any_zoom(win):
    path = make_photo(win.tmp, "a.jpg", date=False)
    tab = open_photo(win, path)
    pv = tab.preview
    tab.cb_erase.setChecked(True)
    want = (300, 500, 420, 560)                     # photo pixels
    got = []
    pv.rect_drawn.connect(lambda *r: got.append(r))

    def mark():
        tab.btn_select_area.setChecked(True)
        settle(tab)
        a, b = pv._from_photo(want[0], want[1]), pv._from_photo(want[2], want[3])
        drag(pv, a, b)
        settle(tab)

    mark()                                          # at Fit: to within a screen pixel
    at_fit = tab._erase_rects[path][-1]
    tol_fit = 1 / pv.scale() + 1
    for _ in range(12):
        pv.zoom_in(QPointF(pv.width() * 0.4, pv.height() * 0.5))
    pv._centre = ((want[0] + want[2]) / 2 + 20, (want[1] + want[3]) / 2 + 10)       # the place in view
    pv._relayout()
    assert pv.scale() > 2
    mark()                                          # the zoom is kept through the mode change
    assert pv.scale() > 2
    assert len(got) == 2 and len(tab._erase_rects[path]) == 2
    for fit_val, zoomed_val, w in zip(got[0], got[1], want):
        assert abs(fit_val - w) <= tol_fit
        assert abs(zoomed_val - w) <= 1
    # what the tab keeps for the photo (relative to the corner): the same at both zooms
    zoomed = tab._erase_rects[path][-1]
    assert zoomed["anchor"] == at_fit["anchor"]
    for key in ("dx", "dy", "w", "h"):
        assert abs(zoomed[key] - at_fit[key]) <= tol_fit


def test_frames_keep_their_size_and_a_cross_still_removes_the_area(win):
    path = make_photo(win.tmp, "a.jpg")
    tab = open_photo(win, path)
    tab.cb_erase.setChecked(True)
    mark_the_date(tab, path)
    pv = tab.preview
    assert pv._areas, "the marked area should be shown"
    area = pv._areas[0]
    for steps in (0, 4, 8):
        pv.reset_view()
        for _ in range(steps):
            pv.zoom_in()
        pv._centre = ((area["box"][0] + area["box"][2]) / 2, (area["box"][1] + area["box"][3]) / 2)
        pv._relayout()
        frames = pv._frames()
        assert frames, steps
        f = frames[0][1]
        box = pv._to_widget(area["box"]).adjusted(-3, -3, 3, 3)
        assert f.width() == pytest.approx(box.width())          # the margin is a fixed 3 px at any zoom
    removed = []
    pv.area_removed.connect(removed.append)
    button = pv._button_rect(pv._frames()[0][1])
    mouse(pv, QEvent.MouseButtonPress, button.center())
    assert len(removed) == 1


def test_a_frame_out_of_view_has_no_cross(win):
    path = make_photo(win.tmp, "a.jpg")
    tab = open_photo(win, path)
    tab.cb_erase.setChecked(True)
    mark_the_date(tab, path)
    pv = tab.preview
    for _ in range(8):
        pv.zoom_in()
    area = pv._areas[0]["box"]
    pv._centre = (area[0] - 3000, area[1] - 3000)    # looking at the far corner
    pv._relayout()
    assert pv._frames() == []


def test_dragging_a_frame_edge_does_not_pan(win):
    path = make_photo(win.tmp, "a.jpg")
    tab = open_photo(win, path)
    tab.cb_erase.setChecked(True)
    mark_the_date(tab, path)
    pv = tab.preview
    for _ in range(4):
        pv.zoom_in()
    area = pv._areas[0]["box"]
    pv._centre = ((area[0] + area[2]) / 2, (area[1] + area[3]) / 2)
    pv._relayout()
    frame = pv._frames()[0][1]
    centre = pv._centre
    drag(pv, QPointF(frame.left(), frame.center().y()), QPointF(frame.left() + 50, frame.center().y() + 20))
    assert pv._centre == centre
    drag(pv, QPointF(5, 5), QPointF(30, 30))        # empty photo: pans
    assert pv._centre != centre


def test_zoom_survives_a_setting_a_toggle_and_a_sharper_render(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    for _ in range(8):
        pv.zoom_in(QPointF(pv.width() * 0.3, pv.height() * 0.3))
    settle(tab)                                      # the sharper render has come
    zoom, centre = pv.scale(), pv._centre
    tab.cb_erase.setChecked(True)                    # a setting
    settle(tab)
    assert pv.scale() == pytest.approx(zoom) and pv._centre == pytest.approx(centre, abs=0.5)
    tab.btn_original.setChecked(True)                # result -> original
    settle(tab)
    assert pv.scale() == pytest.approx(zoom) and not pv.is_fit()
    tab.btn_original.setChecked(False)
    settle(tab)
    assert pv.scale() == pytest.approx(zoom)
    tab.combo_resize.setCurrentIndex(1)
    settle(tab)
    assert pv.scale() == pytest.approx(zoom)


def test_zoomed_in_the_picture_is_rendered_sharper_and_only_as_far_as_needed(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg", size=(3200, 2400)))
    pv = tab.preview
    fit_side = max(pv._pixmap.width(), pv._pixmap.height())
    assert fit_side < 2400
    asked = []
    original = tab._renderer.request
    tab._renderer.request = lambda *a, **k: (asked.append(k.get("max_side")), original(*a, **k))[1]
    for _ in range(40):
        pv.zoom_in()                                 # 800 %: more than the photo has
    pump(0.1)
    assert not asked                                 # not while the zooming goes on
    settle(tab)
    assert len(asked) == 1 and asked[0] == 3200      # the photo's own size, not 8x of it
    assert max(pv._pixmap.width(), pv._pixmap.height()) == 3200
    pv.zoom_by(0.9)
    pv.zoom_by(1.1)
    settle(tab)
    assert len(asked) == 1                           # already sharp enough: no more renders


def test_zoom_goes_back_to_fit_for_another_photo(win):
    a, b = make_photo(win.tmp, "a.jpg"), make_photo(win.tmp, "b.jpg")
    tab = open_photo(win, a)
    win.library.add([b])
    pump(0.3)
    pv = tab.preview
    for _ in range(6):
        pv.zoom_in()
    tab.grid.select_path(b)
    settle(tab)
    assert pv.is_fit() and tab.btn_zoom_fit.text() == "Fit"


def test_window_resize_keeps_fit_fitted_and_the_zoom(win):
    tab = open_photo(win, make_photo(win.tmp, "a.jpg"))
    pv = tab.preview
    r = pv._img_rect
    assert r.width() <= pv.width() + 0.5 and r.height() <= pv.height() + 0.5
    win.resize(1500, 950)
    settle(tab)
    r = pv._img_rect
    assert pv.is_fit() and (abs(r.width() - pv.width()) < 1.5 or abs(r.height() - pv.height()) < 1.5)
    for _ in range(6):
        pv.zoom_in()
    z = pv.percent()
    win.resize(1400, 900)
    settle(tab)
    assert pv.percent() == z


# ── Sheet and page previews ───────────────────────────────────────────────────
def test_ctrl_wheel_zooms_the_sheet_around_the_pointer(win):
    view = win.excel_tab.grid_preview
    port = view.viewport()
    z = view.zoom()
    wheel(port, QPointF(200, 150), 120)
    assert view.zoom() > z
    wheel(port, QPointF(200, 150), -120)
    assert view.zoom() == z
    wheel(port, QPointF(200, 150), -120 * 5)
    assert view.zoom() == 0.4
    # the sheet point under the pointer stays under it
    view.horizontalScrollBar().setRange(0, 5000)
    view.verticalScrollBar().setRange(0, 5000)
    view.horizontalScrollBar().setValue(300)
    view.verticalScrollBar().setValue(200)
    at = QPointF(260, 180)
    sheet = ((300 + at.x() - view.ROW_NUM_W) / view.zoom(), (200 + at.y() - view.HEADER_H) / view.zoom())
    wheel(port, at, 120)
    now = ((view.horizontalScrollBar().value() + at.x() - view.ROW_NUM_W) / view.zoom(),
           (view.verticalScrollBar().value() + at.y() - view.HEADER_H) / view.zoom())
    assert now[0] == pytest.approx(sheet[0], abs=3) and now[1] == pytest.approx(sheet[1], abs=3)


def test_small_trackpad_wheel_steps_are_added_up(win):
    view = win.excel_tab.grid_preview
    z = view.zoom()
    for _ in range(5):
        wheel(view.viewport(), QPointF(100, 100), 20)     # 5 x 20 is not yet a notch
    assert view.zoom() == z
    wheel(view.viewport(), QPointF(100, 100), 20)
    assert view.zoom() > z


def test_pinch_zooms_the_sheet_and_the_page(win):
    for view, z in ((win.excel_tab.grid_preview, None), (win.word_tab.page_preview, None)):
        z = view.zoom()
        pinch(view.viewport(), QPointF(150, 120), 0.4)
        assert view.zoom() > z, view
        z = view.zoom()
        pinch(view.viewport(), QPointF(150, 120), -0.4)
        assert view.zoom() < z, view


def test_ctrl_wheel_zooms_the_page(win):
    view = win.word_tab.page_preview
    port = view.viewport()
    wheel(port, QPointF(150, 120), -120)
    assert view.zoom() == 0.6
    wheel(port, QPointF(150, 120), 120)
    wheel(port, QPointF(150, 120), 120)
    assert view.zoom() == 1.5
