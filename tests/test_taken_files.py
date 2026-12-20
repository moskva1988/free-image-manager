"""Pictures taken out of a file wait in the system's temporary folder, not
beside the person's file, and are gone when the program closes."""
import os
import tempfile
import time

import pytest

from app.core import taken_files


@pytest.fixture(autouse=True)
def fresh():
    taken_files.remove_all()
    yield
    taken_files.remove_all()


def test_the_folder_is_in_the_temporary_folder_not_beside_the_file(tmp_path):
    source = tmp_path / "report.docx"
    folder = taken_files.folder_for(source)
    assert os.path.basename(folder) == "report - photos"
    assert os.path.realpath(folder).startswith(os.path.realpath(tempfile.gettempdir()))
    assert not os.path.realpath(folder).startswith(os.path.realpath(str(tmp_path)))
    assert taken_files.folder_for(tmp_path / "book.xlsx").startswith(os.path.dirname(folder))   # one root per run


def test_closing_removes_what_was_taken_out(tmp_path):
    folder = taken_files.folder_for(tmp_path / "book.xlsx")
    os.makedirs(folder)
    with open(os.path.join(folder, "Sheet photo-01.png"), "wb") as fh:
        fh.write(b"x")
    root = os.path.dirname(folder)
    taken_files.remove_all()
    assert not os.path.exists(root)
    again = taken_files.folder_for(tmp_path / "book.xlsx")          # taking out after that still works
    assert os.path.isdir(os.path.dirname(again)) and os.path.dirname(again) != root


def test_old_leftovers_of_this_program_go_and_nothing_else(tmp_path):
    now = time.time()
    old = tmp_path / (taken_files.PREFIX + "old"); old.mkdir(); (old / "a.png").write_bytes(b"x")
    new = tmp_path / (taken_files.PREFIX + "new"); new.mkdir()
    other = tmp_path / "somebody-else-old"; other.mkdir()
    for path in (old, other):
        os.utime(path, (now - 8 * 24 * 3600, now - 8 * 24 * 3600))
    taken_files.remove_leftovers(base=str(tmp_path), now=now)
    assert not old.exists() and new.exists() and other.exists()


def test_closing_the_window_removes_them(qt_application, monkeypatch, tmp_path):
    from PyQt5.QtCore import QSettings, Qt
    import app.ui.main_window as mw
    monkeypatch.setattr(mw, "SETTINGS_ORG", "FreeImageManagerTests")
    win = mw.MainWindow()
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    folder = taken_files.folder_for(tmp_path / "book.xlsx")
    os.makedirs(folder)
    win.close()
    QSettings("FreeImageManagerTests", "FreeImageManagerTests").clear()
    assert not os.path.exists(os.path.dirname(folder))
