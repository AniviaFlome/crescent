#!/usr/bin/env bash
# Build portable Crescent release artifacts using PyInstaller:
#   - dist/crescent-linux-x86_64   (PyInstaller --onefile standalone binary)
#   - dist/Crescent-x86_64.AppImage (PyInstaller --onedir wrapped with appimagetool)
#
# Usage:
#   bash scripts/build-portable.sh          # build both artifacts
#   bash scripts/build-portable.sh --smoke  # smoke-test both artifacts offscreen
set -euo pipefail
cd "$(dirname "$0")/.."

APP_ID="io.github.aniviaflome.Crescent"
BIN_OUT="dist/crescent-linux-x86_64"
ONEDIR_OUT="dist/crescent"
APPDIR="dist/AppDir"
APPIMAGE_OUT="dist/Crescent-x86_64.AppImage"

run_smoke() {
  local label="$1"
  shift
  local tmp
  tmp="$(mktemp -d)"
  mkdir -p "$tmp/home" "$tmp/config" "$tmp/cache" "$tmp/run"
  chmod 700 "$tmp/run"
  echo "Smoke testing ${label}..."
  HOME="$tmp/home" \
  XDG_CONFIG_HOME="$tmp/config" \
  XDG_CACHE_HOME="$tmp/cache" \
  XDG_RUNTIME_DIR="$tmp/run" \
  QT_QPA_PLATFORM=offscreen \
  "$@" --version
  HOME="$tmp/home" \
  XDG_CONFIG_HOME="$tmp/config" \
  XDG_CACHE_HOME="$tmp/cache" \
  XDG_RUNTIME_DIR="$tmp/run" \
  QT_QPA_PLATFORM=offscreen \
  "$@" --help-engines
  HOME="$tmp/home" \
  XDG_CONFIG_HOME="$tmp/config" \
  XDG_CACHE_HOME="$tmp/cache" \
  XDG_RUNTIME_DIR="$tmp/run" \
  QT_QPA_PLATFORM=offscreen \
  "$@" --ui-smoke
  rm -rf "$tmp"
}

if [ "${1:-}" = "--smoke" ]; then
  if [ ! -x "$BIN_OUT" ]; then
    echo "ERROR: $BIN_OUT not found or not executable" >&2
    exit 1
  fi
  if [ ! -x "$APPIMAGE_OUT" ]; then
    echo "ERROR: $APPIMAGE_OUT not found or not executable" >&2
    exit 1
  fi
  run_smoke "standalone binary" "./$BIN_OUT"
  if [ -f /.dockerenv ] || [ -f /run/.containerenv ]; then
    smoke_appimage="$(mktemp --suffix=.AppImage)"
    cp -f "$APPIMAGE_OUT" "$smoke_appimage"
    chmod +x "$smoke_appimage"
    dd if=/dev/zero of="$smoke_appimage" bs=1 count=3 seek=8 conv=notrunc status=none
    run_smoke "AppImage" "$smoke_appimage" --appimage-extract-and-run
    rm -f "$smoke_appimage"
  else
    run_smoke "AppImage" "./$APPIMAGE_OUT" --appimage-extract-and-run
  fi
  echo "Portable smoke tests passed."
  exit 0
fi

bash scripts/build-translations.sh

STAGE_DIR="build/portable-stage"
NATIVE_DIR="$STAGE_DIR/native"
BRIDGE_DIR="$STAGE_DIR/lunabridge"
rm -rf "$STAGE_DIR" "$APPDIR" "$ONEDIR_OUT"
mkdir -p "$NATIVE_DIR" "$BRIDGE_DIR" dist

if command -v cc >/dev/null 2>&1 && [ -f csrc/crescent_hook_preload.c ]; then
  cc -shared -fPIC -O2 csrc/crescent_hook_preload.c -ldl -pthread \
    -o "$NATIVE_DIR/libcrescent_hook.so"
fi

if [ -f csrc/crescent_lunabridge.c ] \
   && command -v i686-w64-mingw32-gcc >/dev/null 2>&1 \
   && command -v x86_64-w64-mingw32-gcc >/dev/null 2>&1; then
  i686-w64-mingw32-gcc -O2 -Wall -Wextra csrc/crescent_lunabridge.c \
    -o "$BRIDGE_DIR/crescent-lunabridge32.exe"
  x86_64-w64-mingw32-gcc -O2 -Wall -Wextra csrc/crescent_lunabridge.c \
    -o "$BRIDGE_DIR/crescent-lunabridge64.exe"
fi

PYINSTALLER_ARGS=(
  --noconfirm
  --clean
  --runtime-hook packaging/pyinstaller/runtime_hook.py
  --add-data "src/crescent/ui/assets:crescent/ui/assets"
  --add-data "src/crescent/translations:crescent/translations"
  --collect-data rapidocr_onnxruntime
  --collect-submodules crescent
  --exclude-module PySide6.QtWebEngineCore
  --exclude-module PySide6.QtWebEngineWidgets
  --exclude-module PySide6.QtWebEngineQuick
  --exclude-module PySide6.QtQml
  --exclude-module PySide6.QtQuick
  --exclude-module PySide6.QtQuickWidgets
  --exclude-module PySide6.QtQuick3D
  --exclude-module PySide6.Qt3DCore
  --exclude-module PySide6.Qt3DRender
  --exclude-module PySide6.QtMultimedia
  --exclude-module PySide6.QtPdf
  --exclude-module PySide6.QtCharts
  --exclude-module PySide6.QtDataVisualization
  --exclude-module torch
  --exclude-module tkinter
)

if [ -f "$NATIVE_DIR/libcrescent_hook.so" ]; then
  PYINSTALLER_ARGS+=(--add-binary "$NATIVE_DIR/libcrescent_hook.so:crescent/native")
fi
if [ -f "$BRIDGE_DIR/crescent-lunabridge32.exe" ] && [ -f "$BRIDGE_DIR/crescent-lunabridge64.exe" ]; then
  PYINSTALLER_ARGS+=(--add-data "$BRIDGE_DIR:crescent/lunabridge")
fi

echo "Building standalone binary: $BIN_OUT"
python3 -m PyInstaller \
  --onefile \
  --name crescent-linux-x86_64 \
  "${PYINSTALLER_ARGS[@]}" \
  packaging/pyinstaller/entry.py
chmod +x "$BIN_OUT"

echo "Building onedir bundle for AppImage: $ONEDIR_OUT"
python3 -m PyInstaller \
  --onedir \
  --name crescent \
  "${PYINSTALLER_ARGS[@]}" \
  packaging/pyinstaller/entry.py

echo "Packaging AppImage: $APPIMAGE_OUT"
mkdir -p \
  "$APPDIR/usr/lib/crescent" \
  "$APPDIR/usr/share/applications" \
  "$APPDIR/usr/share/metainfo" \
  "$APPDIR/usr/share/icons/hicolor/scalable/apps"

cp -a "$ONEDIR_OUT/." "$APPDIR/usr/lib/crescent/"
cp -f assets/crescent.svg "$APPDIR/crescent.svg"
cp -f assets/crescent.svg "$APPDIR/usr/share/icons/hicolor/scalable/apps/crescent.svg"
cp -f assets/crescent.desktop "$APPDIR/${APP_ID}.desktop"
cp -f assets/crescent.desktop "$APPDIR/usr/share/applications/${APP_ID}.desktop"
cp -f "assets/${APP_ID}.metainfo.xml" "$APPDIR/usr/share/metainfo/${APP_ID}.metainfo.xml"

cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/crescent/crescent" "$@"
EOF
chmod +x "$APPDIR/AppRun"

if command -v appimagetool >/dev/null 2>&1; then
  rm -f "$APPIMAGE_OUT"
  if [ -e /dev/fuse ] && [ ! -f /.dockerenv ] && [ ! -f /run/.containerenv ]; then
    ARCH=x86_64 appimagetool "$APPDIR" "$APPIMAGE_OUT"
  else
    APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 appimagetool "$APPDIR" "$APPIMAGE_OUT"
  fi
  chmod +x "$APPIMAGE_OUT"
else
  echo "WARN: appimagetool not found; AppDir staged at $APPDIR" >&2
fi

ls -lh "$BIN_OUT" "$APPIMAGE_OUT" 2>/dev/null || true
