"""Where pictures taken out of a workbook or a document are kept.

They are files the program needs only while it runs: they wait on the list to
be placed again. So they go to the system's temporary folder, never beside the
person's own file, and are removed when the program closes (and, should it have
been stopped without closing, at a later start).
"""
import atexit
import os
import shutil
import tempfile
import time
from pathlib import Path

PREFIX = "free-image-manager-taken-"
STALE_AFTER = 7 * 24 * 3600          # a folder left this long by a program that did not close

_root: str | None = None


def folder_for(source) -> str:
    """The folder for pictures taken out of ``source`` (a .xlsx or a .docx)."""
    global _root
    if _root is None or not os.path.isdir(_root):
        _root = tempfile.mkdtemp(prefix=PREFIX)
    return os.path.join(_root, f"{Path(source).stem} - photos")


def remove_all() -> None:
    """Remove everything this run has taken out (on closing the program)."""
    global _root
    if _root is not None:
        shutil.rmtree(_root, ignore_errors=True)
    _root = None


def remove_leftovers(base: str | None = None, now: float | None = None) -> None:
    """Remove the folders of earlier runs that were stopped without closing.
    Only folders of this program, and only old ones: another copy of the
    program may be running and still need its own."""
    base = base or tempfile.gettempdir()
    now = time.time() if now is None else now
    try:
        entries = list(os.scandir(base))
    except OSError:
        return
    for entry in entries:
        try:
            if (entry.name.startswith(PREFIX) and entry.path != _root
                    and entry.is_dir(follow_symlinks=False)
                    and now - entry.stat(follow_symlinks=False).st_mtime > STALE_AFTER):
                shutil.rmtree(entry.path, ignore_errors=True)
        except OSError:
            continue


atexit.register(remove_all)
