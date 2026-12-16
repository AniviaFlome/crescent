#!/usr/bin/env bash
# Build the Crescent Lite portable AppDir + AppImage via linuxdeploy + pip wheels.
# Run inside `nix develop` (needs python + pip) on x86_64 Linux.
#
# Crescent Lite limits (intentional, not a bug):
#   - Capture: X11 mss or Wayland *wlroots* grim/slurp only; no xdg-desktop-portal
#     ScreenCast/PipeWire capture stack is bundled.
#   - Overlay: frameless always-on-top Qt fallback only; no GTK layer-shell
#     click-through overlay (no PyGObject/pycairo GTK bindings).
#   - CPU-only OCR: RapidOCR/ONNXRuntime/OpenCV headless; no CUDA/torch.
#   - Bundles Qt Quick/QML, compiled translations, native preload hook, and the
#     LunaHook crescent-lunabridge32.exe/64.exe Windows bridge executables.
# Output: dist/Crescent-Lite-x86_64.AppImage.
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/build-translations.sh || true
APP=dist/Crescent-Lite-x86_64.AppImage
APPDIR=dist/AppDir
if [ "${SKIP_PIP:-0}" != 1 ]; then
  rm -rf "$APPDIR"
  mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons"
  # Crescent Lite is CPU-only by default: install only Crescent + RapidOCR
  # (onnxruntime CPU + opencv-python-headless), avoiding CUDA/nvidia/torch/manga-ocr
  # and the portal/layer-shell GTK stack.
  # Opt in to MangaOCR with WITH_MANGA=1 (still uses CPU-only torch wheels).
  if [ "${WITH_MANGA:-0}" = 1 ]; then
    python -m pip install --extra-index-url https://download.pytorch.org/whl/cpu \
      '.[ocr]' --target "$APPDIR/usr/lib/crescent" 2>&1 | tail -n3
  else
    python -m pip install . \
      'rapidocr-onnxruntime==1.4.4' \
      'onnxruntime>=1.17' \
      'opencv-python-headless>=4.8' \
      --target "$APPDIR/usr/lib/crescent" 2>&1 | tail -n3
  fi
  # Optional offline Argos Translate provider (large; opt-in via WITH_ARGOS=1).
  if [ "${WITH_ARGOS:-0}" = 1 ]; then
    python -m pip install 'argostranslate>=1.9' \
      --target "$APPDIR/usr/lib/crescent" 2>&1 | tail -n3
  fi
  # Optional Japanese tokenizer/furigana (fugashi + unidic-lite; opt-in via WITH_DICT=1).
  if [ "${WITH_DICT:-0}" = 1 ]; then
    python -m pip install 'fugashi>=1.3' 'unidic-lite>=1.0' \
      --target "$APPDIR/usr/lib/crescent" 2>&1 | tail -n3
  fi
  # Optional online TTS engine (edge-tts; opt-in via WITH_TTS=1; never default).
  if [ "${WITH_TTS:-0}" = 1 ]; then
    python -m pip install 'edge-tts>=6.1' \
      --target "$APPDIR/usr/lib/crescent" 2>&1 | tail -n3
  fi
  # rapidocr pulls in the GUI opencv-python wheel while the project asks for
  # opencv-python-headless; both install a `cv2` module and the last one wins.
  # Force the headless build so the AppImage does not depend on Qt5/FFmpeg
  # GUI libraries that are pruned below.
  python -m pip install --no-deps --upgrade --force-reinstall 'opencv-python-headless>=4.8' \
    --target "$APPDIR/usr/lib/crescent" 2>&1 | tail -n1
else
  mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons"
fi
cp -r src/crescent "$APPDIR/usr/lib/crescent/" 2>/dev/null || true
if command -v cc >/dev/null 2>&1 && [ -f csrc/crescent_hook_preload.c ]; then
  cc -shared -fPIC -O2 csrc/crescent_hook_preload.c -ldl -pthread -o "$APPDIR/usr/lib/crescent/libcrescent_hook.so" || true
fi
# Bundle the Windows LunaHook JSON-lines bridge executables (32/64-bit).
BRIDGE_DIR="$APPDIR/usr/share/crescent/lunabridge"
mkdir -p "$BRIDGE_DIR"
if [ -f csrc/crescent_lunabridge.c ] \
   && command -v i686-w64-mingw32-gcc >/dev/null 2>&1 \
   && command -v x86_64-w64-mingw32-gcc >/dev/null 2>&1; then
  i686-w64-mingw32-gcc -O2 -Wall -Wextra csrc/crescent_lunabridge.c \
    -o "$BRIDGE_DIR/crescent-lunabridge32.exe"
  x86_64-w64-mingw32-gcc -O2 -Wall -Wextra csrc/crescent_lunabridge.c \
    -o "$BRIDGE_DIR/crescent-lunabridge64.exe"
elif [ -n "${CRESCENT_LUNABRIDGE_DIR:-}" ] \
   && [ -f "$CRESCENT_LUNABRIDGE_DIR/crescent-lunabridge32.exe" ] \
   && [ -f "$CRESCENT_LUNABRIDGE_DIR/crescent-lunabridge64.exe" ]; then
  cp -f "$CRESCENT_LUNABRIDGE_DIR/crescent-lunabridge32.exe" "$BRIDGE_DIR/"
  cp -f "$CRESCENT_LUNABRIDGE_DIR/crescent-lunabridge64.exe" "$BRIDGE_DIR/"
elif [ -f result/share/crescent/lunabridge/crescent-lunabridge32.exe ] \
   && [ -f result/share/crescent/lunabridge/crescent-lunabridge64.exe ]; then
  cp -f result/share/crescent/lunabridge/crescent-lunabridge{32,64}.exe "$BRIDGE_DIR/"
elif command -v nix >/dev/null 2>&1; then
  BRIDGE_OUT="$(nix build --no-link --print-out-paths .#packages.x86_64-linux.lunabridge 2>/dev/null | tail -n1 || true)"
  if [ -n "$BRIDGE_OUT" ] \
     && [ -f "$BRIDGE_OUT/share/crescent/lunabridge/crescent-lunabridge32.exe" ] \
     && [ -f "$BRIDGE_OUT/share/crescent/lunabridge/crescent-lunabridge64.exe" ]; then
    cp -f "$BRIDGE_OUT/share/crescent/lunabridge/crescent-lunabridge"{32,64}.exe "$BRIDGE_DIR/"
  fi
fi
if [ ! -f "$BRIDGE_DIR/crescent-lunabridge32.exe" ] || [ ! -f "$BRIDGE_DIR/crescent-lunabridge64.exe" ]; then
  echo "WARN: crescent-lunabridge32/64.exe not found; install gcc-mingw-w64 or set CRESCENT_LUNABRIDGE_DIR" >&2
fi
mkdir -p "$APPDIR/usr/share/icons/hicolor/scalable/apps"
cp assets/crescent.svg "$APPDIR/usr/share/icons/hicolor/scalable/apps/crescent.svg"
cp assets/crescent.svg "$APPDIR/crescent.svg"
# Crescent Lite: drop GPU blobs + WebEngine (they break linuxdeploy with
# missing RDMA deps like libmlx5 and bloat the image by GBs).
rm -rf "$APPDIR/usr/lib/crescent/nvidia" "$APPDIR/usr/lib/crescent/triton" \
  "$APPDIR/usr/lib/crescent/cuda_pathfinder" "$APPDIR/usr/lib/crescent/cuda_bindings" \
  "$APPDIR/usr/lib/crescent/torch/test" "$APPDIR/usr/lib/crescent/torch/_inductor" \
  "$APPDIR/usr/lib/crescent/torch/bin" \
  "$APPDIR/usr/lib/crescent/PySide6/Qt/lib/libQt6WebEngine*" \
  "$APPDIR/usr/lib/crescent/PySide6_WebEngine" \
  "$APPDIR/usr/lib/crescent/PySide6/Qt/plugins/designer" \
  "$APPDIR/usr/lib/crescent/PySide6/Qt/plugins/egldeviceintegrations" \
  "$APPDIR/usr/lib/crescent/PySide6/Qt/plugins/platformthemes" \
  "$APPDIR/usr/lib/crescent/PySide6/Qt/plugins/printsupport" \
  "$APPDIR/usr/lib/crescent/PySide6/Qt/plugins/sqldrivers" \
  "$APPDIR/usr/lib/crescent/PySide6/Qt/plugins/texttospeech" \
  "$APPDIR/usr/lib/crescent/PySide6/Qt/plugins/qmltooling"

# --- Slim the bundle -------------------------------------------------------
# Crescent uses QtCore/QtGui/QtWidgets + QtQuick/QML (Basic style) + platform
# plugins. Everything else (WebEngine, 3D, Charts, Multimedia, Pdf, Sql, ...)
# is dead weight measured in hundreds of MB.
SL="$APPDIR/usr/lib/crescent"
rm -rf "$SL"/PySide6/QtWebEngine*.abi3.so "$SL"/PySide6/QtQuick3D*.abi3.so \
  "$SL"/PySide6/Qt3D*.abi3.so "$SL"/PySide6/QtLabs* \
  "$SL"/PySide6/QtCharts*.abi3.so "$SL"/PySide6/QtDataVisualization*.abi3.so \
  "$SL"/PySide6/QtMultimedia*.abi3.so "$SL"/PySide6/QtPdf*.abi3.so \
  "$SL"/PySide6/QtSql*.abi3.so "$SL"/PySide6/QtTest*.abi3.so \
  "$SL"/PySide6/QtNfc*.abi3.so "$SL"/PySide6/QtPositioning*.abi3.so \
  "$SL"/PySide6/QtSensors*.abi3.so "$SL"/PySide6/QtSerialPort*.abi3.so \
  "$SL"/PySide6/QtSerialBus*.abi3.so \
  "$SL"/PySide6/QtSpatialAudio*.abi3.so "$SL"/PySide6/QtTextToSpeech*.abi3.so \
  "$SL"/PySide6/QtWebChannel*.abi3.so "$SL"/PySide6/QtWebSockets*.abi3.so \
  "$SL"/PySide6/QtRemoteObjects*.abi3.so "$SL"/PySide6/QtScxml*.abi3.so \
  "$SL"/PySide6/QtBluetooth*.abi3.so "$SL"/PySide6/QtNetworkAuth*.abi3.so \
  "$SL"/PySide6/QtHttpServer*.abi3.so "$SL"/PySide6/QtGraphs*.abi3.so \
  "$SL"/PySide6/QtLocation*.abi3.so "$SL"/PySide6/QtStateMachine*.abi3.so \
  "$SL"/PySide6/QtUiTools*.abi3.so "$SL"/PySide6/QtHelp*.abi3.so \
  "$SL"/PySide6/QtDesigner*.abi3.so "$SL"/PySide6/QtSvgWidgets*.abi3.so \
  "$SL"/PySide6/QtOpenGLWidgets*.abi3.so "$SL"/PySide6/QtConcurrent*.abi3.so \
  "$SL"/PySide6/QtXml*.abi3.so "$SL"/PySide6/QtPrintSupport*.abi3.so \
  "$SL"/PySide6_WebEngine "$SL"/PySide6/examples "$SL"/PySide6/include \
  "$SL"/PySide6/typesystems "$SL"/PySide6/glue \
  "$SL"/PySide6/assistant "$SL"/PySide6/designer "$SL"/PySide6/linguist \
  "$SL"/PySide6/lrelease "$SL"/PySide6/lupdate "$SL"/PySide6/qmlformat \
  "$SL"/PySide6/qmllint "$SL"/PySide6/qmlls "$SL"/PySide6/qsb \
  "$SL"/PySide6/balsam "$SL"/PySide6/balsamui "$SL"/PySide6/doc 2>/dev/null || true
rm -rf "$SL"/PySide6/Qt/lib/libQt6WebEngine* \
  "$SL"/PySide6/Qt/lib/libQt6Quick3D* "$SL"/PySide6/Qt/lib/libQt6Labs* \
  "$SL"/PySide6/Qt/lib/libQt6FFmpegStub* \
  "$SL"/PySide6/Qt/lib/libQt6Multimedia* "$SL"/PySide6/Qt/lib/libQt6Pdf* \
  "$SL"/PySide6/Qt/lib/libQt6Charts* "$SL"/PySide6/Qt/lib/libQt6DataVisualization* \
  "$SL"/PySide6/Qt/lib/libQt6Designer* "$SL"/PySide6/Qt/lib/libQt6Help* \
  "$SL"/PySide6/Qt/lib/libQt6Sql* "$SL"/PySide6/Qt/lib/libQt6Test* \
  "$SL"/PySide6/Qt/lib/libQt6Nfc* "$SL"/PySide6/Qt/lib/libQt6Positioning* \
  "$SL"/PySide6/Qt/lib/libQt6Sensors* "$SL"/PySide6/Qt/lib/libQt6SerialPort* \
  "$SL"/PySide6/Qt/lib/libQt6SerialBus* \
  "$SL"/PySide6/Qt/lib/libQt6SpatialAudio* "$SL"/PySide6/Qt/lib/libQt6TextToSpeech* \
  "$SL"/PySide6/Qt/lib/libQt6WebChannel* "$SL"/PySide6/Qt/lib/libQt6WebSockets* \
  "$SL"/PySide6/Qt/lib/libQt6RemoteObjects* "$SL"/PySide6/Qt/lib/libQt6Scxml* \
  "$SL"/PySide6/Qt/lib/libQt6Bluetooth* "$SL"/PySide6/Qt/lib/libQt6NetworkAuth* \
  "$SL"/PySide6/Qt/lib/libQt6HttpServer* "$SL"/PySide6/Qt/lib/libQt6Graphs* \
  "$SL"/PySide6/Qt/lib/libQt6Location* "$SL"/PySide6/Qt/lib/libQt6StateMachine* \
  "$SL"/PySide6/Qt/lib/libQt6UiTools* \
  "$SL"/PySide6/Qt/lib/libQt6WaylandCompositor* "$SL"/PySide6/Qt/lib/libQt6Core5Compat* \
  "$SL"/PySide6/Qt/lib/libQt6EglFS* "$SL"/PySide6/Qt/lib/libQt6EglFs* \
  "$SL"/PySide6/Qt/lib/libQt6WaylandEglCompositorHwIntegration* \
  "$SL"/PySide6/Qt/lib/libQt6QuickTest* "$SL"/PySide6/Qt/lib/libQt6QmlLocalStorage* \
  "$SL"/PySide6/Qt/lib/libav* "$SL"/PySide6/Qt/lib/libsw* \
  "$SL"/PySide6/Qt/libexec 2>/dev/null || true
# Qt plugins: keep only what a widgets app on Wayland/X11 uses.
PL="$SL/PySide6/Qt/plugins"
find "$PL" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | while read -r d; do
  case "$(basename "$d")" in
    platforms|platforminputcontexts|platformthemes|imageformats|iconengines|styles|tls|wayland-decoration-client|wayland-graphics-integration-client|wayland-shell-integration|xcbglintegrations|renderers) ;;
    *) rm -rf "$d" ;;
  esac
done
# eglfs is an embedded-device platform; drop it so linuxdeploy does not chase
# the pruned EglFS integration libraries.
rm -f "$PL"/platforms/libqeglfs.so "$PL"/platforms/libqlinuxfb.so 2>/dev/null || true
# --- Slim QML: keep QtQuick core + Controls.Basic + Effects -----------------
QML="$SL/PySide6/Qt/qml"
rm -rf \
  "$QML"/QtQuick3D "$QML"/Qt5Compat "$QML"/Qt3D "$QML"/QtCharts \
  "$QML"/QtGraphs "$QML"/QtDataVisualization "$QML"/QtMultimedia \
  "$QML"/QtLocation "$QML"/QtPositioning "$QML"/QtSensors \
  "$QML"/QtWebSockets "$QML"/QtWebEngine "$QML"/QtTextToSpeech \
  "$QML"/QtTest "$QML"/QtWayland "$QML"/Qt \
  "$QML"/QtRemoteObjects "$QML"/QtScxml "$QML"/QtWebChannel \
  "$QML"/QtWebView "$QML"/QtQml/StateMachine \
  "$QML"/QtQuick/Controls/FluentWinUI3 "$QML"/QtQuick/Controls/Material \
  "$QML"/QtQuick/Controls/Universal "$QML"/QtQuick/Controls/Imagine \
  "$QML"/QtQuick/Controls/Fusion "$QML"/QtQuick/Controls/Native \
  "$QML"/QtQuick/Controls/designer "$QML"/QtQuick/Scene2D \
  "$QML"/QtQuick/Scene3D "$QML"/QtQuick/Particles "$QML"/QtQuick/Timeline \
  "$QML"/QtQuick/VirtualKeyboard "$QML"/QtQuick/Pdf "$QML"/QtQuick/LocalStorage \
  "$QML"/QtQuick/tooling "$QML"/QtQuick/VectorImage "$QML"/QtQuick/Shapes \
  "$QML"/QtQuick/Dialogs 2>/dev/null || true
# Crescent Lite intentionally has NO portal or GTK layer-shell stack: strip any
# PyGObject/pycairo/GTK/GStreamer/portal Python bindings that leaked in from a
# host Python or an opt-in install. Capture/overlay fall back to X11 mss,
# wlroots grim/slurp, and the frameless Qt overlay.
rm -rf "$SL"/gi "$SL"/PyGObject* "$SL"/pygobject* "$SL"/cairo \
  "$SL"/pycairo* "$SL"/_cairo* "$SL"/dbus_next* \
  "$SL"/PyGObject-*.dist-info "$SL"/pygobject-*.dist-info \
  "$SL"/pycairo-*.dist-info "$SL"/cairo-*.dist-info \
  "$SL"/dbus_next-*.dist-info 2>/dev/null || true
# Duplicate OpenCV: headless is what RapidOCR needs; drop the GUI wheel's libs.
rm -rf "$SL"/opencv_python.libs "$SL"/opencv_python-*.dist-info "$SL"/cv2/qt 2>/dev/null || true
# PDF image plugin depends on the pruned QtPdf module.
rm -f "$SL"/PySide6/Qt/plugins/imageformats/libqpdf.so 2>/dev/null || true
# MangaOCR (torch + transformers), Argos Translate (torch/stanza) and the
# optional Japanese tokenizer (fugashi + unidic-lite) are optional in the
# AppImage: RapidOCR is the primary engine. Build with WITH_MANGA=1,
# WITH_ARGOS=1 or WITH_DICT=1 to keep those runtime stacks.
if [ "${WITH_MANGA:-0}" != 1 ] && [ "${WITH_ARGOS:-0}" != 1 ]; then
  rm -rf "$SL"/torch "$SL"/torchgen "$SL"/functorch "$SL"/transformers \
    "$SL"/manga_ocr "$SL"/tokenizers "$SL"/safetensors "$SL"/huggingface_hub \
    "$SL"/torch-*.dist-info "$SL"/transformers-*.dist-info "$SL"/manga_ocr-*.dist-info \
    "$SL"/tokenizers-*.dist-info "$SL"/safetensors-*.dist-info \
    "$SL"/huggingface_hub-*.dist-info 2>/dev/null || true
fi
if [ "${WITH_MANGA:-0}" != 1 ] && [ "${WITH_ARGOS:-0}" != 1 ] && [ "${WITH_DICT:-0}" != 1 ]; then
  rm -rf "$SL"/fugashi "$SL"/unidic_lite "$SL"/jaconv "$SL"/sentencepiece \
    "$SL"/fugashi-*.dist-info "$SL"/unidic_lite-*.dist-info \
    "$SL"/jaconv-*.dist-info "$SL"/sentencepiece-*.dist-info 2>/dev/null || true
fi

# Bundle CPython so the AppImage is self-contained (no host python needed).
PYBIN="$(readlink -f "$(command -v python3)")"
PYHOME="$(dirname "$(dirname "$PYBIN")")"
cp -f "$PYBIN" "$APPDIR/usr/bin/python3.12"
ln -sf python3.12 "$APPDIR/usr/bin/python3"
# nix store dirs are read-only: make writable before removing/replacing
if [ -d "$APPDIR/usr/lib/python3.12" ]; then
  chmod -R u+rwX "$APPDIR/usr/lib/python3.12" 2>/dev/null || true
  rm -rf "$APPDIR/usr/lib/python3.12" || true
fi
cp -r "$PYHOME/lib/python3.12" "$APPDIR/usr/lib/python3.12"
chmod -R u+rwX "$APPDIR/usr/lib/python3.12" 2>/dev/null || true
rm -rf "$APPDIR/usr/lib/python3.12/site-packages" "$APPDIR/usr/lib/python3.12/test" \
  "$APPDIR/usr/lib/python3.12/idlelib" "$APPDIR/usr/lib/python3.12/tkinter" \
  "$APPDIR/usr/lib/python3.12/ensurepip" || true
find "$APPDIR/usr/lib/python3.12" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
# Remove /nix/store dependence: bundle the glibc loader + core libs and
# rewrite rpaths to $ORIGIN-relative paths. The wrapper execs the bundled
# loader explicitly (interpreter paths cannot contain $ORIGIN).
LOADER="$(patchelf --print-interpreter "$PYBIN" 2>/dev/null || true)"
if [ -n "$LOADER" ] && [ -e "$LOADER" ]; then
  REAL_LOADER="$(readlink -f "$LOADER")"
  LDIR="$(dirname "$REAL_LOADER")"
  cp -f "$REAL_LOADER" "$APPDIR/usr/lib/ld-linux-x86-64.so.2"
  for l in libc.so.6 libm.so.6 libdl.so.2 libpthread.so.0 librt.so.1 libutil.so.1; do
    [ -e "$LDIR/$l" ] && cp -fL "$LDIR/$l" "$APPDIR/usr/lib/$l"
  done
fi
BUILD_ID="${CRESCENT_BUILD_ID:-$(git rev-parse --short HEAD 2>/dev/null || echo appimage)}"
cat > "$APPDIR/usr/bin/crescent" <<EOF
#!/usr/bin/env bash
HERE="\$(dirname "\$(readlink -f "\$0")")"
LIB="\$HERE/../lib"
unset PYTHONHOME
export PYTHONPATH="\$LIB/crescent:\${PYTHONPATH:-}"
export CRESCENT_HOOK_PRELOAD_LIB="\${CRESCENT_HOOK_PRELOAD_LIB:-\$LIB/crescent/libcrescent_hook.so}"
export CRESCENT_LUNABRIDGE_DIR="\${CRESCENT_LUNABRIDGE_DIR:-\$HERE/../share/crescent/lunabridge}"
export CRESCENT_ARTIFACT="\${CRESCENT_ARTIFACT:-Crescent Lite}"
export CRESCENT_BUILD_ID="\${CRESCENT_BUILD_ID:-$BUILD_ID}"
export QT_QPA_PLATFORM="\${QT_QPA_PLATFORM:-wayland;xcb}"
if [ -x "\$LIB/ld-linux-x86-64.so.2" ] && [ -x "\$HERE/python3.12" ]; then
  exec "\$LIB/ld-linux-x86-64.so.2" --library-path "\$LIB:\$LIB/crescent" "\$HERE/python3.12" -m crescent "\$@"
fi
exec "\$HERE/python3.12" -m crescent "\$@"
EOF
chmod +x "$APPDIR/usr/bin/crescent"

rm -f "$APPDIR/usr/share/applications/crescent.desktop" "$APPDIR/crescent.desktop"
mkdir -p "$APPDIR/usr/share/applications" "$APPDIR/usr/share/metainfo"
# Explicit Crescent Lite desktop identity: keep the shared app id/actions from
# assets/crescent.desktop, but name the artifact and state its X11/grim/wlroots
# limits (no portal capture, no GTK layer-shell overlay) in Name/Comment.
LITE_DESKTOP="$APPDIR/usr/share/applications/io.github.aniviaflome.Crescent.desktop"
sed \
  -e 's/^Name=Crescent$/Name=Crescent Lite/' \
  -e 's|^Comment=.*|Comment=Crescent Lite — OCR-first game translator (X11/grim/wlroots; no portal or layer-shell)|' \
  assets/crescent.desktop > "$LITE_DESKTOP"
cp "$LITE_DESKTOP" "$APPDIR/io.github.aniviaflome.Crescent.desktop"
cp assets/io.github.aniviaflome.Crescent.metainfo.xml "$APPDIR/usr/share/metainfo/io.github.aniviaflome.Crescent.metainfo.xml"

# libstdc++/libgcc are on linuxdeploy's blacklist but PySide6 needs them;
# bundle them so the image does not depend on the host C++ runtime.
GCCLIB="$(patchelf --print-rpath "$PYBIN" 2>/dev/null | tr ':' '\n' | grep -m1 'gcc' || true)"
if [ -z "$GCCLIB" ] || [ ! -e "$GCCLIB/libstdc++.so.6" ]; then
  if command -v cc >/dev/null 2>&1; then
    STDCXX="$(cc -print-file-name=libstdc++.so.6 2>/dev/null || true)"
    [ -e "$STDCXX" ] && GCCLIB="$(dirname "$(readlink -f "$STDCXX")")"
  fi
fi
if [ -n "$GCCLIB" ] && [ -e "$GCCLIB/libstdc++.so.6" ]; then
  cp -fL "$GCCLIB/libstdc++.so.6" "$APPDIR/usr/lib/libstdc++.so.6" 2>/dev/null || true
  [ -e "$GCCLIB/libgcc_s.so.1" ] && cp -fL "$GCCLIB/libgcc_s.so.1" "$APPDIR/usr/lib/libgcc_s.so.1" 2>/dev/null || true
fi

# linuxdeploy rewrites rpaths; re-apply $ORIGIN-relative ones afterwards so
# the bundled interpreter never needs /nix/store.
fix_rpaths() {
  # nix store copies are read-only; patchelf needs write access
  chmod u+w "$APPDIR/usr/bin/python3.12" 2>/dev/null || true
  patchelf --set-rpath '$ORIGIN/../lib:$ORIGIN' "$APPDIR/usr/bin/python3.12" 2>/dev/null || \
    echo "WARN: could not rewrite rpath of python3.12"
  if [ -f "$APPDIR/usr/lib/libpython3.12.so.1.0" ]; then
    chmod u+w "$APPDIR/usr/lib/libpython3.12.so.1.0" 2>/dev/null || true
    patchelf --set-rpath '$ORIGIN' "$APPDIR/usr/lib/libpython3.12.so.1.0" 2>/dev/null || \
      echo "WARN: could not rewrite rpath of libpython3.12"
  fi
}

export ARCH="${ARCH:-x86_64}"
if command -v linuxdeploy >/dev/null 2>&1; then
  linuxdeploy --appdir "$APPDIR"
  fix_rpaths
  if command -v linuxdeploy-plugin-appimage >/dev/null 2>&1; then
    linuxdeploy-plugin-appimage --appdir "$APPDIR"
  elif linuxdeploy --list-plugins 2>/dev/null | grep -q appimage; then
    linuxdeploy --appdir "$APPDIR" --output appimage
  else
    echo "appimage output plugin not on PATH; AppDir deployed at $APPDIR"
    echo "Get it: curl -L -o linuxdeploy-plugin-appimage <release-url> && chmod +x"
  fi
  # linuxdeploy-plugin-appimage names the file from the desktop entry and
  # writes it to the current directory; collect it at the explicit Lite name
  # dist/Crescent-Lite-x86_64.AppImage.
  for f in Crescent-Lite*.AppImage Crescent_Lite*.AppImage Crescent-*.AppImage *.AppImage; do
    if [ -f "$f" ] && [ "$(readlink -f "$f")" != "$(readlink -f "$APP" 2>/dev/null || echo none)" ]; then
      mv -f "$f" "$APP"
      break
    fi
  done
  echo "Built Crescent Lite: $APP"
  ls -lh "$APP" 2>/dev/null || echo "WARN: $APP not found"
else
  echo "linuxdeploy not found; AppDir staged at $APPDIR"
  echo "Install linuxdeploy and rerun, or run: ./scripts/run.sh"
fi
