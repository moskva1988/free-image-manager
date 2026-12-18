"""The program's own icon: for its windows, the Windows taskbar and the Dock.

The icon built into the .exe is only the picture of the file. A window gets
its picture from the program while it runs, and without one Windows shows a
blank, generic window icon on the taskbar.
"""
import sys
from pathlib import Path

from PyQt5.QtGui import QIcon

# What Windows groups this program's windows under on the taskbar.
APP_ID = "moskva1988.FreeImageManager"
# The icon files lie beside main.py, and at the root of a packaged program.
_ROOT = Path(__file__).resolve().parent.parent.parent


def icon_path() -> Path:
    return _ROOT / ("icon.ico" if sys.platform == "win32" else "icon.png")


def app_icon() -> QIcon:
    return QIcon(str(icon_path()))


def claim_taskbar() -> None:
    """Tell Windows this is a program of its own, before any window exists:
    otherwise the taskbar may file it under the icon of whatever started it."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
