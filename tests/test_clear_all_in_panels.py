"""Clear all on the Insert into Excel and Insert into Word tabs: the same
button as on the Photos tab, emptying the one list of photos they share."""
import pytest

pytest.importorskip("PyQt5")
from PIL import Image
from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtWidgets import QApplication, QMessageBox

from app.ui import main_window

ORG = "FreeImageManagerTests"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(main_window, "SETTINGS_ORG", ORG)
    win = main_window.MainWindow()
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    paths = []
    for i in range(3):
        path = tmp_path / f"photo-{i}.jpg"
        Image.new("RGB", (320, 240), (40 * i, 90, 160)).save(path)
        paths.append(str(path))
    win.library.add(paths)
    yield win
    win.close()
    QSettings(ORG, ORG).clear()
    QSettings(ORG, main_window.APP_NAME).clear()


@pytest.mark.parametrize("tab", ["excel_tab", "word_tab"])
def test_the_tab_has_clear_all_like_the_photos_tab(window, tab):
    button = getattr(window, tab).panel.btn_clear
    assert button.text() == window.photos_tab.btn_clear.text() == "Clear all"


@pytest.mark.parametrize("tab", ["excel_tab", "word_tab"])
def test_clear_all_empties_the_shared_list_after_a_yes(window, tab, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    assert window.library.count() == 3
    getattr(window, tab).panel.btn_clear.click()
    assert window.library.count() == 0


@pytest.mark.parametrize("tab", ["excel_tab", "word_tab"])
def test_clear_all_keeps_the_list_after_a_no(window, tab, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    getattr(window, tab).panel.btn_clear.click()
    assert window.library.count() == 3
