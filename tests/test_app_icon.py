"""The program's icon reaches its windows (the Windows taskbar takes it from there)."""
import pytest

pytest.importorskip("PyQt5")
from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtWidgets import QApplication

from app.ui import main_window
from app.ui.app_icon import app_icon, claim_taskbar, icon_path

ORG = "FreeImageManagerTests"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_the_icon_file_is_there_and_holds_pictures(qapp):
    assert icon_path().is_file()
    assert app_icon().availableSizes()


def test_claiming_the_taskbar_never_fails():
    claim_taskbar()          # does nothing off Windows, and must not raise on it


def test_the_main_window_carries_the_icon(qapp, monkeypatch):
    monkeypatch.setattr(main_window, "SETTINGS_ORG", ORG)
    try:
        window = main_window.MainWindow()
        window.setAttribute(Qt.WA_DontShowOnScreen, True)
        assert not window.windowIcon().isNull()
        window.close()
    finally:
        QSettings(ORG, ORG).clear()
        QSettings(ORG, main_window.APP_NAME).clear()
