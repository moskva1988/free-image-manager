"""Small building blocks shared by the tabs."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import QDateTime, QEvent, QPoint, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView, QFrame, QListView, QListWidget, QListWidgetItem,
    QVBoxLayout, QWidget,
)

from qfluentwidgets import (
    CardWidget, DateTimeEdit, SingleDirectionScrollArea, SmoothScrollDelegate,
    StrongBodyLabel, isDarkTheme, themeColor,
)

from app.core.imaging import is_supported
from app.core.models import THUMB_SIZE

PATH_ROLE = Qt.UserRole + 2
SETTINGS_WIDTH = 530      # the settings column, same on every tab


def make_card(title: str = "") -> tuple:
    """A card in the app's style: (card, its inner QVBoxLayout)."""
    card = CardWidget()
    lay = QVBoxLayout(card)
    lay.setContentsMargins(10, 8, 10, 8)
    lay.setSpacing(6)
    if title:
        lay.addWidget(StrongBodyLabel(title))
    return card, lay


def settings_column(width: int = SETTINGS_WIDTH) -> tuple:
    """A fixed-width, scrollable column for setting cards:
    (scroll area, layout to add the cards to)."""
    scroll = SingleDirectionScrollArea(orient=Qt.Vertical)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setFixedWidth(width)
    inner = QWidget()
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(0, 0, 12, 0)     # room for the scroll bar
    lay.setSpacing(6)
    scroll.setWidget(inner)
    scroll.enableTransparentBackground()
    return scroll, lay


def themed_datetime_edit() -> DateTimeEdit:
    edit = DateTimeEdit()
    edit.setDisplayFormat("yyyy-MM-dd HH:mm")
    edit.setDateTime(QDateTime.currentDateTime())
    return edit


def to_py_datetime(qdt: QDateTime) -> datetime | None:
    if qdt is None or not qdt.isValid():
        return None
    d, t = qdt.date(), qdt.time()
    return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute(), t.second())


def placeholder_icon(size: int = THUMB_SIZE) -> QIcon:
    """Neutral square shown until a thumbnail is decoded."""
    pm = QPixmap(size, size)
    pm.fill(QColor(128, 128, 128, 40))
    return QIcon(pm)


class PreviewView(QWidget):
    """Shows one image, fitted and centered, and lets it be zoomed.

    It can also show the areas that will be erased — a dashed frame with a
    remove button in its top-right corner — and let the user mark a new area
    by dragging. Area coordinates are pixels of the original photo.

    Zoom: ``Fit`` (the whole image in the view) up to ``MAX_ZOOM`` screen
    pixels per photo pixel; the buttons and wheel notches go along ``LADDER``. The view is kept as a zoom and a centre in photo
    pixels, so a new picture of the same photo (another setting, a sharper
    render) lands exactly where the old one was. Frames, crosses and the
    selection band stay the same size on screen at any zoom.
    """

    area_removed = pyqtSignal(dict)
    rect_drawn = pyqtSignal(int, int, int, int)
    zoom_changed = pyqtSignal()         # the zoom (or what it is relative to) changed

    BUTTON = 20
    LADDER = (10, 15, 25, 33, 50, 67, 100, 150, 200, 300, 400, 600, 800)   # % of the photo's pixels
    STEP = 1.25                         # one notch of a smooth (trackpad) wheel
    MAX_ZOOM = 8.0                      # screen px per photo px: 800 %
    EDGE_GRAB = 6                       # px around a frame's outline that is "the frame"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._message = "Add photos to see a preview"
        self._view_box = None           # part of the original the image shows
        self._areas: list[dict] = []
        self._img_rect = QRectF()
        self._select = False
        self._drag_from = self._drag_to = None      # the band being drawn, in photo px
        self._hover = -1
        self._upscale = 1.0
        self._space = None              # "photo" (view_box known) or "sheet" (a close-up sheet)
        self._zoom: float | None = None             # logical px per photo px; None = Fit
        self._centre = (0.0, 0.0)                   # photo px in the middle of the view
        self._natural = 1.0             # the most Fit enlarges a small image
        self._pan: tuple | None = None  # (mouse pos, centre) while dragging the picture
        self.setMinimumHeight(160)
        self.setMouseTracking(True)

    # ── Content ───────────────────────────────────────────────────────────
    def set_pixmap(self, pixmap: QPixmap | None, view_box=None, areas=(), upscale: float = 1.0):
        """``view_box``: (l, t, r, b) of the original shown by the image, or
        None when areas can't be drawn on it. ``upscale``: how far a small
        image may be enlarged (a close-up is worth enlarging). The zoom and the
        place being looked at are kept, see ``reset_view``."""
        self._pixmap = pixmap if pixmap is not None and not pixmap.isNull() else None
        self._view_box = view_box if self._pixmap is not None else None
        self._areas = list(areas) if self._view_box else []
        self._upscale = upscale
        self._hover = -1
        self._drag_from = self._drag_to = None
        if self._pixmap is not None:
            space = "photo" if self._view_box else "sheet"
            if space != self._space:                 # the coordinates mean something else now
                self._zoom = None
            self._space = space
            if self._zoom is None:
                self._natural = self._natural_scale()
        self._relayout()
        self.update()
        self.zoom_changed.emit()

    def set_message(self, text: str):
        self._message = text
        if self._pixmap is None:
            self.update()

    def set_select_mode(self, on: bool):
        self._select = on
        self._drag_from = self._drag_to = None
        self._update_cursor()
        self.update()

    # ── Zoom ──────────────────────────────────────────────────────────────
    def _box(self) -> tuple:
        """The part of the world the picture covers: photo px, or the sheet's own px."""
        if self._view_box:
            return tuple(self._view_box)
        size = self._pixmap.size() if self._pixmap is not None else None
        return (0, 0, size.width(), size.height()) if size else (0, 0, 1, 1)

    def _natural_scale(self) -> float:
        l, t, r, b = self._box()
        return self._upscale * self._pixmap.width() / max(1, r - l) / self.devicePixelRatioF()

    def fit_scale(self) -> float:
        """Logical px per photo px with the whole image in view."""
        if self._pixmap is None:
            return 1.0
        l, t, r, b = self._box()
        return max(1e-6, min(self.width() / max(1, r - l), self.height() / max(1, b - t), self._natural))

    def max_scale(self) -> float:
        return max(self.fit_scale(), self.MAX_ZOOM / self.devicePixelRatioF())

    def scale(self) -> float:
        """Logical px per photo px now."""
        return self.fit_scale() if self._zoom is None else self._zoom

    def is_fit(self) -> bool:
        return self._zoom is None

    def can_zoom_in(self) -> bool:
        return self._pixmap is not None and self.scale() < self.max_scale() * 0.999

    def percent(self) -> int | None:
        """Screen px per photo px, in percent (100 = one to one); None at Fit."""
        return None if self._zoom is None else round(self._zoom * self.devicePixelRatioF() * 100)

    def device_scale(self) -> float:
        """Screen (device) px per photo px now."""
        return self.scale() * self.devicePixelRatioF()

    def reset_view(self):
        """Back to Fit (a new photo)."""
        if self._zoom is not None:
            self._zoom = None
            self._pan = None
            self._relayout()
            self.update()
            self._update_cursor()
            self.zoom_changed.emit()

    def zoom_fit(self):
        self.reset_view()

    def _percent_now(self) -> float:
        return self.scale() * self.devicePixelRatioF() * 100

    def zoom_in(self, anchor=None):
        """To the next level of the ladder above the present zoom."""
        if self._pixmap is None:
            return
        now = self._percent_now()
        for level in self.LADDER:
            if level > now * 1.002 and level / 100 / self.devicePixelRatioF() <= self.max_scale() * 1.001:
                self.zoom_to(level / 100 / self.devicePixelRatioF(), anchor)
                return

    def zoom_out(self, anchor=None):
        """To the next level below; at or below Fit it is Fit again."""
        if self._pixmap is None or self._zoom is None:
            return
        now = self._percent_now()
        fit = self.fit_scale() * self.devicePixelRatioF() * 100
        lower = [v for v in self.LADDER if v < now * 0.998 and v > fit * 1.005]
        if lower:
            self.zoom_to(lower[-1] / 100 / self.devicePixelRatioF(), anchor)
        else:
            self.reset_view()

    def zoom_by(self, factor: float, anchor=None):
        """Smooth zoom (pinch, a fine wheel) by ``factor``."""
        if self._pixmap is not None and factor > 0:
            self.zoom_to(self.scale() * factor, anchor)

    def zoom_to(self, new: float, anchor=None):
        """Zoom to ``new`` (logical px per photo px) keeping the point under
        ``anchor`` (a point in the view; the middle by default) where it is."""
        if self._pixmap is None:
            return
        fit, old = self.fit_scale(), self.scale()
        new = min(self.max_scale(), new)
        if new <= fit * 1.005:
            self.reset_view()
            return
        if abs(new - old) < 1e-9:
            return
        a = QPointF(anchor) if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        spot = self._to_photo_free(a)              # the photo point under the anchor
        self._zoom = new
        self._centre = (spot[0] - (a.x() - self.width() / 2) / new,
                        spot[1] - (a.y() - self.height() / 2) / new)
        self._relayout()
        self.update()
        self._update_cursor()
        self.zoom_changed.emit()

    def pan_by(self, dx: float, dy: float):
        """Move the picture by (dx, dy) screen px."""
        if self._zoom is None:
            return
        s = self._zoom
        self._centre = (self._centre[0] - dx / s, self._centre[1] - dy / s)
        self._relayout()
        self.update()

    # ── Geometry ──────────────────────────────────────────────────────────
    def _relayout(self):
        """Where the picture is in the view (``_img_rect``), from zoom and centre."""
        if self._pixmap is None:
            self._img_rect = QRectF()
            return
        l, t, r, b = self._box()
        cw, ch = max(1, r - l), max(1, b - t)
        s = self.scale()
        w, h = cw * s, ch * s
        if self._zoom is None:
            cx, cy = (l + r) / 2, (t + b) / 2
        else:
            cx, cy = self._centre
            half_w, half_h = self.width() / 2 / s, self.height() / 2 / s
            cx = (l + r) / 2 if w <= self.width() else min(r - half_w, max(l + half_w, cx))
            cy = (t + b) / 2 if h <= self.height() else min(b - half_h, max(t + half_h, cy))
            self._centre = (cx, cy)
        self._img_rect = QRectF(self.width() / 2 - (cx - l) * s, self.height() / 2 - (cy - t) * s, w, h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()
        self.zoom_changed.emit()

    def _to_widget(self, box) -> QRectF:
        l, t, r, b = self._view_box
        sx = self._img_rect.width() / max(1, r - l)
        sy = self._img_rect.height() / max(1, b - t)
        return QRectF(self._img_rect.x() + (box[0] - l) * sx, self._img_rect.y() + (box[1] - t) * sy,
                      (box[2] - box[0]) * sx, (box[3] - box[1]) * sy)

    def _to_photo_free(self, pos: QPointF) -> tuple[float, float]:
        """The photo point under a point of the view (not held to the photo's edges)."""
        l, t, r, b = self._box()
        if self._img_rect.isNull():
            return (l + r) / 2, (t + b) / 2
        fx = (pos.x() - self._img_rect.x()) / max(1e-9, self._img_rect.width())
        fy = (pos.y() - self._img_rect.y()) / max(1e-9, self._img_rect.height())
        return l + fx * (r - l), t + fy * (b - t)

    def _to_photo(self, pos: QPointF) -> tuple[float, float]:
        l, t, r, b = self._box()
        x, y = self._to_photo_free(pos)
        return min(r, max(l, x)), min(b, max(t, y))

    def _from_photo(self, x: float, y: float) -> QPointF:
        l, t, r, b = self._box()
        return QPointF(self._img_rect.x() + (x - l) / max(1, r - l) * self._img_rect.width(),
                       self._img_rect.y() + (y - t) / max(1, b - t) * self._img_rect.height())

    def _button_rect(self, frame: QRectF) -> QRectF:
        """Remove button on the frame's top-right corner, kept inside the widget."""
        size = self.BUTTON
        x = min(self.width() - size - 2, max(2, frame.right() - size / 2))
        y = min(self.height() - size - 2, max(2, frame.top() - size / 2))
        return QRectF(x, y, size, size)

    def _frames(self):
        """(area, frame on screen) for the areas that are in view."""
        if not self._view_box:
            return []
        out = []
        view = QRectF(self.rect())
        for area in self._areas:
            frame = self._to_widget(area["box"]).intersected(self._img_rect)
            if frame.width() > 1 and frame.height() > 1:
                frame = frame.adjusted(-3, -3, 3, 3)
                if frame.intersects(view):
                    out.append((area, frame))
        return out

    def _button_at(self, pos) -> int:
        for i, (_area, frame) in enumerate(self._frames()):
            if self._button_rect(frame).contains(pos):
                return i
        return -1

    def _on_frame_edge(self, pos) -> bool:
        g = self.EDGE_GRAB
        p = QPointF(pos)
        for _area, frame in self._frames():
            if frame.adjusted(-g, -g, g, g).contains(p) and not frame.adjusted(g, g, -g, -g).contains(p):
                return True
        return False

    def _can_pan(self) -> bool:
        return self._zoom is not None and self._pixmap is not None

    def _update_cursor(self):
        if self._pan is not None:
            self.setCursor(Qt.ClosedHandCursor)
        elif self._hover >= 0:
            self.setCursor(Qt.PointingHandCursor)
        elif self._select:
            self.setCursor(Qt.CrossCursor)
        elif self._can_pan():
            self.setCursor(Qt.OpenHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    # ── Mouse, wheel, pinch ───────────────────────────────────────────────
    def mousePressEvent(self, event):
        if event.button() == Qt.MiddleButton:
            if self._can_pan():
                self._start_pan(event.pos())
            return
        if event.button() != Qt.LeftButton:
            return
        i = self._button_at(event.pos()) if self._view_box else -1
        if i >= 0:
            self.area_removed.emit(self._frames()[i][0])
        elif self._select and self._view_box:
            if self._img_rect.contains(event.pos()):
                self._drag_from = self._drag_to = self._to_photo(QPointF(event.pos()))
        elif self._can_pan() and not self._on_frame_edge(event.pos()):
            self._start_pan(event.pos())

    def _start_pan(self, pos):
        self._pan = (QPointF(pos), self._centre)
        self._update_cursor()

    def mouseMoveEvent(self, event):
        if self._pan is not None:
            start, centre = self._pan
            self._centre = centre
            self._pan = None
            self.pan_by(event.pos().x() - start.x(), event.pos().y() - start.y())
            self._pan = (start, centre)
            return
        if self._drag_from is not None:
            self._drag_to = self._to_photo(QPointF(event.pos()))
            self.update()
            return
        hover = self._button_at(event.pos())
        if hover != self._hover:
            self._hover = hover
            self._update_cursor()
            self.update()

    def mouseReleaseEvent(self, event):
        if self._pan is not None and event.button() in (Qt.LeftButton, Qt.MiddleButton):
            self._pan = None
            self._update_cursor()
            return
        if self._drag_from is None:
            return
        start, end = self._drag_from, self._to_photo(QPointF(event.pos()))
        self._drag_from = self._drag_to = None
        self.update()
        s = self.scale()
        if abs(end[0] - start[0]) * s < 6 or abs(end[1] - start[1]) * s < 6:
            return
        x1, y1 = start
        x2, y2 = end
        self.rect_drawn.emit(int(min(x1, x2)), int(min(y1, y2)),
                             int(round(max(x1, x2))), int(round(max(y1, y2))))

    def leaveEvent(self, _event):
        if self._hover != -1:
            self._hover = -1
            self._update_cursor()
            self.update()

    def wheelEvent(self, event):
        if self._pixmap is None:
            event.ignore()
            return
        delta = event.angleDelta().y() or event.angleDelta().x()
        if event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            # Ctrl (⌘ on a Mac) + wheel: zoom around the pointer
            if abs(delta) >= 120:               # a wheel notch: one level of the ladder
                for _ in range(abs(delta) // 120):
                    (self.zoom_in if delta > 0 else self.zoom_out)(QPointF(event.pos()))
            elif delta:                         # a trackpad: smooth
                self.zoom_by(self.STEP ** (delta / 120), QPointF(event.pos()))
            event.accept()
        elif self._can_pan():
            pixels = event.pixelDelta()
            if pixels.isNull():
                angle = event.angleDelta()
                pixels = QPoint(angle.x() // 2, angle.y() // 2)       # a notch (120) moves 60 px
            self.pan_by(pixels.x(), pixels.y())
            event.accept()
        else:
            event.ignore()

    def event(self, event):
        if event.type() == QEvent.NativeGesture and event.gestureType() == Qt.ZoomNativeGesture:
            self.zoom_by(1.0 + event.value(), QPointF(event.localPos()))      # trackpad pinch
            event.accept()
            return True
        return super().event(event)

    # ── Painting ──────────────────────────────────────────────────────────
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dark = isDarkTheme()
        p.fillRect(self.rect(), QColor(0, 0, 0, 60) if dark else QColor(0, 0, 0, 14))
        if self._pixmap is None:
            p.setPen(QColor(255, 255, 255, 140) if dark else QColor(0, 0, 0, 120))
            p.drawText(self.rect(), Qt.AlignCenter, self._message)
            return
        self._relayout()
        # only the part in view is drawn, so a very high zoom costs no more than Fit
        view = self._img_rect.intersected(QRectF(self.rect()))
        if view.width() > 0 and view.height() > 0:
            k = self._pixmap.width() / max(1e-9, self._img_rect.width())      # pixmap px per view px
            src = QRectF((view.x() - self._img_rect.x()) * k, (view.y() - self._img_rect.y()) * k,
                         view.width() * k, view.height() * k)
            # up close each pixel is shown as it is, so a spot can be picked exactly
            p.setRenderHint(QPainter.SmoothPixmapTransform, k * self.devicePixelRatioF() > 0.5)
            p.drawPixmap(view, self._pixmap, src)

        accent = themeColor()
        for i, (area, frame) in enumerate(self._frames()):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 170), 3))            # dark edge under the dashes,
            p.drawRect(frame)                                  # so they show on any photo
            # the area the AI works on, in the accent colour: not one to erase
            pen = QPen(accent if area.get("kind") == "ai" else QColor("#ffffff"), 1.6, Qt.DashLine)
            pen.setDashPattern([4, 3])
            p.setPen(pen)
            p.drawRect(frame)
            button = self._button_rect(frame)
            p.setPen(QPen(QColor("#ffffff"), 1.4))
            p.setBrush(QColor("#d13438") if i == self._hover else QColor(20, 20, 20, 230))
            p.drawEllipse(button)
            c, d = button.center(), self.BUTTON * 0.2
            p.setPen(QPen(QColor("#ffffff"), 1.8))
            p.drawLine(QPointF(c.x() - d, c.y() - d), QPointF(c.x() + d, c.y() + d))
            p.drawLine(QPointF(c.x() - d, c.y() + d), QPointF(c.x() + d, c.y() - d))

        if self._drag_from is not None and self._drag_to is not None:
            band = QRectF(self._from_photo(*self._drag_from),
                          self._from_photo(*self._drag_to)).normalized().intersected(self._img_rect)
            p.setPen(QPen(QColor(0, 0, 0, 170), 3))
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 50))
            p.drawRect(band)
            pen = QPen(accent, 1.6, Qt.DashLine)
            pen.setDashPattern([4, 3])
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(band)


class ThumbGrid(QListWidget):
    """Thumbnails of the shared photo list. Files and folders can be dropped in."""

    files_dropped = pyqtSignal(list)

    def __init__(self, thumbs, parent=None):
        super().__init__(parent)
        self._thumbs = thumbs
        self._placeholder = placeholder_icon()
        self._by_path: dict[str, QListWidgetItem] = {}
        self._flagged: set[str] = set()
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setIconSize(QSize(THUMB_SIZE, THUMB_SIZE))
        self.setGridSize(QSize(THUMB_SIZE + 20, THUMB_SIZE + 36))
        self.setUniformItemSizes(True)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self._scroll = SmoothScrollDelegate(self)
        thumbs.ready.connect(self._on_thumb_ready)
        self.apply_theme()

    def apply_theme(self):
        accent = themeColor()
        text = "#f0f0f0" if isDarkTheme() else "#1a1a1a"
        hover = "rgba(255,255,255,18)" if isDarkTheme() else "rgba(0,0,0,12)"
        self.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; }"
            f"QListWidget::item {{ color: {text}; border: 2px solid transparent;"
            " border-radius: 6px; padding: 2px; }"
            f"QListWidget::item:hover {{ background: {hover}; }}"
            f"QListWidget::item:selected {{ color: {text};"
            f" background: rgba({accent.red()},{accent.green()},{accent.blue()},45);"
            f" border: 2px solid {accent.name()}; }}"
        )

    # ── Content ───────────────────────────────────────────────────────────
    def set_paths(self, paths):
        selected = set(self.selected_paths())
        current = self.current_path()
        self.blockSignals(True)
        self.clear()
        self._by_path = {}
        for p in paths:
            item = QListWidgetItem(self._label(p))
            item.setData(PATH_ROLE, p)
            item.setToolTip(p)
            item.setTextAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            pm = self._thumbs.pixmap(p)
            item.setIcon(QIcon(pm) if pm is not None and not pm.isNull() else self._placeholder)
            self.addItem(item)
            self._by_path[p] = item
            if p in selected:
                item.setSelected(True)
        if current in self._by_path:
            self.setCurrentItem(self._by_path[current])
        self.blockSignals(False)
        self.itemSelectionChanged.emit()

    def _on_thumb_ready(self, path):
        item = self._by_path.get(path)
        if item is not None:
            pm = self._thumbs.pixmap(path)
            if pm is not None and not pm.isNull():
                item.setIcon(QIcon(pm))

    def _label(self, path) -> str:
        return ("⚠ " if path in self._flagged else "") + Path(path).name

    def set_flagged(self, paths):
        """Mark photos that need a look (shown with a warning sign)."""
        self._flagged = set(paths)
        for path, item in self._by_path.items():
            item.setText(self._label(path))

    def select_paths(self, paths):
        self.clearSelection()
        first = None
        for path in paths:
            item = self._by_path.get(path)
            if item is not None:
                item.setSelected(True)
                first = first or item
        if first is not None:
            self.setCurrentItem(first)
            for path in paths:              # setCurrentItem keeps only one selected
                if path in self._by_path:
                    self._by_path[path].setSelected(True)

    def selected_paths(self) -> list[str]:
        rows = sorted(self.row(i) for i in self.selectedItems())
        return [self.item(r).data(PATH_ROLE) for r in rows]

    def current_path(self) -> str | None:
        item = self.currentItem()
        return item.data(PATH_ROLE) if item is not None else None

    def select_path(self, path):
        item = self._by_path.get(path)
        if item is not None:
            self.setCurrentItem(item)

    # ── Drops from the file manager ───────────────────────────────────────
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        found = []
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_dir():
                found += sorted(str(f) for f in p.iterdir() if f.is_file() and is_supported(f))
            elif p.is_file():
                found.append(str(p))
        if found:
            self.files_dropped.emit(found)
            event.acceptProposedAction()
