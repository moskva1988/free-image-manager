# ── Constants ──────────────────────────────────────────────────────────────────
APP_NAME = "Free Image Manager"
APP_VERSION = "2.2.1"
BUILD_NUMBER = "20261220.3"
SETTINGS_ORG = "FreeImageManager"
# The program is free for everyone under the GNU GPL v3 (the LICENSE file):
# it is built on PyQt5 and PyQt-Fluent-Widgets, which are given on those terms.
LICENSE_PAGE = "https://www.gnu.org/licenses/gpl-3.0.html"
SOURCE_PAGE = "https://github.com/moskva1988/free-image-manager"
# «Support the author»: the program's key on the support page, and how many
# photos it must have processed or inserted since the last offer before the next
# one may come. A person is never asked before the program has worked for them.
SUPPORT_KEY = "image-manager"
OFFER_AFTER_PHOTOS = 500
CM_TO_PX_96 = 96 / 2.54
CROP_PRESETS = {
    "None": None,
    "1:1": (1, 1),
    "4:3": (4, 3),
    "3:2": (3, 2),
    "16:9": (16, 9),
    "3:4": (3, 4),
    "2:3": (2, 3),
    "9:16": (9, 16),
}
THUMB_SIZE = 104
GROUP_ICON = "▼"
GROUP_ICON_COLLAPSED = "▶"
