import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")     # tests never need a screen


@pytest.fixture(scope="session", autouse=True)
def qt_application():
    from PyQt5.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def use_flavour(monkeypatch, flavour):
    """Make the program lay sheets out for this Excel, whatever machine the test runs on."""
    from app.core import sheet_layout
    monkeypatch.setattr(sheet_layout, "excel_flavour", lambda: flavour)


@pytest.fixture(autouse=True)
def _excel_flavour_is_windows_unless_a_test_says_otherwise(monkeypatch):
    use_flavour(monkeypatch, "windows")


@pytest.fixture(params=["windows", "mac"])
def flavour(request, monkeypatch):
    """A test that takes this runs once for each Excel flavour."""
    use_flavour(monkeypatch, request.param)
    return request.param
