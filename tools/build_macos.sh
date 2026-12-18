#!/bin/bash
# Builds, signs and notarizes the macOS program on the owner's Mac.
#
#   tools/build_macos.sh                 build + sign + notarize -> dist/Free-Image-Manager-macOS.dmg
#   tools/build_macos.sh --upload v2.0.0 the same, then put the disk image into that GitHub release
#   tools/build_macos.sh --no-notarize   build + sign only (to try things out)
#
# Nothing secret is kept here or on GitHub. The script takes from the login
# keychain of this Mac:
#   - the "Developer ID Application" identity (the signing certificate);
#   - the notarytool profile named by NOTARY_PROFILE (default "fim-notary"),
#     saved once with:  xcrun notarytool store-credentials "fim-notary"
# The Python used is PYTHON, else .venv-build (made on first run from python3).
set -euo pipefail
cd "$(dirname "$0")/.."

NAME="Free Image Manager"
BUNDLE_ID="io.github.moskva1988.free-image-manager"
DMG="Free-Image-Manager-macOS.dmg"
PROFILE="${NOTARY_PROFILE:-fim-notary}"
UPLOAD=""; NOTARIZE=1
while [ $# -gt 0 ]; do
  case "$1" in
    --upload) UPLOAD="$2"; shift 2 ;;
    --no-notarize) NOTARIZE=0; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

say() { printf '\n== %s\n' "$*"; }

# ── Python with the program's libraries and PyInstaller ──────────────────────
if [ -z "${PYTHON:-}" ]; then
  if [ ! -x .venv-build/bin/python ]; then
    say "Making .venv-build"
    python3 -m venv .venv-build
    .venv-build/bin/python -m pip install -q --upgrade pip
    .venv-build/bin/python -m pip install -q -r requirements.txt pyinstaller
  fi
  PYTHON=".venv-build/bin/python"
fi
"$PYTHON" -c "import PyInstaller" 2>/dev/null || "$PYTHON" -m pip install -q pyinstaller

IDENTITY="$(security find-identity -v -p codesigning | awk '/Developer ID Application/ {print $2; exit}')"
[ -n "$IDENTITY" ] || { echo "No 'Developer ID Application' identity in the keychain." >&2; exit 1; }

VERSION="$("$PYTHON" -c 'from app.core.models import APP_VERSION; print(APP_VERSION)')"
BUILD="$("$PYTHON" -c 'from app.core.models import BUILD_NUMBER; print(BUILD_NUMBER)')"
say "$NAME $VERSION (build $BUILD)"

# ── Icon ─────────────────────────────────────────────────────────────────────
rm -rf build/icon.iconset && mkdir -p build/icon.iconset
"$PYTHON" - <<'PY'
from PIL import Image
img = Image.open("icon.png")
for base in (16, 32, 128, 256, 512):
    img.resize((base, base), Image.LANCZOS).save(f"build/icon.iconset/icon_{base}x{base}.png")
    img.resize((base * 2, base * 2), Image.LANCZOS).save(f"build/icon.iconset/icon_{base}x{base}@2x.png")
PY
iconutil -c icns build/icon.iconset -o build/icon.icns

# ── Build ────────────────────────────────────────────────────────────────────
say "Building"
rm -rf "dist/$NAME.app" "dist/$NAME" "dist/$DMG"
"$PYTHON" -m PyInstaller --noconfirm --windowed --log-level WARN \
  --name "$NAME" --icon "$PWD/build/icon.icns" \
  --osx-bundle-identifier "$BUNDLE_ID" \
  --collect-all qfluentwidgets --collect-all rdocx --collect-data docx \
  --add-data "$PWD/app/models:app/models" --add-data "$PWD/icon.png:." \
  --hidden-import=cv2 --hidden-import=segno --hidden-import=piexif \
  --specpath build --workpath build/pyinstaller \
  main.py
APP="dist/$NAME.app"
PLIST="$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier $BUNDLE_ID" "$PLIST"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "$PLIST"
/usr/libexec/PlistBuddy -c "Add :CFBundleVersion string $BUILD" "$PLIST" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :CFBundleVersion $BUILD" "$PLIST"

# ── Sign: every program file inside, deepest first, then the app itself ──────
say "Signing"
MAIN="$APP/Contents/MacOS/$NAME"
count=0
while IFS= read -r f; do
  [ "$f" = "$MAIN" ] && continue
  if file -b "$f" | grep -q "Mach-O"; then
    codesign --force --timestamp --options runtime -s "$IDENTITY" "$f" 2>/dev/null \
      || { echo "could not sign: $f" >&2; exit 1; }
    count=$((count + 1))
  fi
done < <(find "$APP/Contents" -type f | awk '{print length($0), $0}' | sort -rn | cut -d' ' -f2-)
find "$APP/Contents" -type d -name "*.framework" | awk '{print length($0), $0}' | sort -rn | cut -d' ' -f2- \
  | while IFS= read -r d; do codesign --force --timestamp --options runtime -s "$IDENTITY" "$d" 2>/dev/null || true; done
codesign --force --timestamp --options runtime --entitlements tools/macos-entitlements.plist -s "$IDENTITY" "$MAIN" 2>/dev/null
codesign --force --timestamp --options runtime --entitlements tools/macos-entitlements.plist -s "$IDENTITY" "$APP" 2>/dev/null
codesign --verify --deep --strict "$APP"
echo "signed $count files and the app"

# ── The signed program must still work ───────────────────────────────────────
say "Self-check of the signed program"
REPORT="build/selfcheck.txt"; rm -f "$REPORT"
"$MAIN" --self-check "$REPORT" >/dev/null 2>&1 || { cat "$REPORT" 2>/dev/null; echo "self-check failed" >&2; exit 1; }
tail -n 1 "$REPORT"

# ── Apple's check of the program itself, so that its mark travels with it ────
unlocked() {   # the notary password is kept where a locked Mac cannot read it
  local said=0
  while ioreg -n Root -d1 -w0 2>/dev/null | grep -q '"CGSSessionScreenIsLocked"=Yes'; do
    [ "$said" = 1 ] || { echo "The Mac is locked: waiting for it to be unlocked..."; said=1; }
    sleep 10
  done
}
notarize() {   # notarize <file>
  unlocked
  xcrun notarytool submit "$1" --keychain-profile "$PROFILE" --wait --timeout 45m \
    | tee build/notary.txt | grep -E "^ *(id|status):" | tail -n 2
  grep -q "status: Accepted" build/notary.txt || { echo "Apple did not accept $1; see build/notary.txt" >&2; exit 1; }
}
if [ "$NOTARIZE" = 1 ]; then
  say "Apple's check of the program (notarization)"
  ditto -c -k --keepParent "$APP" build/to-notarize.zip
  notarize build/to-notarize.zip
  xcrun stapler staple "$APP" >/dev/null
  rm -f build/to-notarize.zip
fi

# ── Disk image: the program and a shortcut to Applications to drag it onto ───
say "Disk image"
rm -rf build/dmg && mkdir -p build/dmg
ditto "$APP" "build/dmg/$NAME.app"
ln -s /Applications build/dmg/Applications
hdiutil create -quiet -volname "$NAME" -srcfolder build/dmg -ov -format UDZO -fs HFS+ "dist/$DMG"
rm -rf build/dmg
codesign --force --timestamp -s "$IDENTITY" "dist/$DMG" 2>/dev/null
if [ "$NOTARIZE" = 1 ]; then
  say "Apple's check of the disk image"
  notarize "dist/$DMG"
  xcrun stapler staple "dist/$DMG" >/dev/null
  spctl -a -vv -t open --context context:primary-signature "dist/$DMG" 2>&1 | grep -E "accepted|rejected|source="
fi

say "Ready: dist/$DMG ($(stat -f %z "dist/$DMG") bytes)"
if [ -n "$UPLOAD" ]; then
  [ "$NOTARIZE" = 1 ] || { echo "not uploading a program Apple has not checked" >&2; exit 1; }
  gh release upload "$UPLOAD" "dist/$DMG" --clobber
  echo "uploaded to release $UPLOAD"
fi
