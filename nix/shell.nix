{
  lib,
  pkgs,
  mkShell,
}:
let
  py = pkgs.python312;
  pyPkgs = py.pkgs;

  runtimeLibs = with pkgs; [
    libGL glib fontconfig freetype libxkbcommon dbus zlib
    stdenv.cc.cc.lib libX11 libxcb libXext libXi libXrender libXtst
    zstd expat libdrm mesa libgbm krb5
    libxcb-cursor libxcb-wm libxcb-image libxcb-keysyms
    libxcb-render-util libxcb-util
    libpulseaudio pcsclite bzip2.out nspr nss
    libXcomposite alsa-lib libXdamage libXfixes libXrandr
    udev libxkbfile libSM libICE
    qt6.qtwayland qt6.qtbase
  ];

  # Extra shared libs PySide6 wheels link against for local AppImage builds.
  appimageLibs = with pkgs; [
    brotli libpsl nghttp2 nghttp3 ngtcp2 libidn2 libssh2 libunistring
    libb2 pcre2 double-conversion systemd openssl curl util-linux.lib
    libselinux harfbuzz libpng wayland vulkan-loader
  ];
in
mkShell {
  packages = [
    py
    pyPkgs.pip
    pyPkgs.virtualenv
    pkgs.qt6.qtbase
    pkgs.qt6.qtwayland
    pkgs.qt6.qtdeclarative
    pkgs.qt6.qtsvg
    pkgs.qt6.qttools
    pkgs.xdg-desktop-portal
    pkgs.xdg-desktop-portal-gtk
    pkgs.xdg-desktop-portal-gnome
    pkgs.pipewire
    pkgs.gst_all_1.gstreamer
    pkgs.gst_all_1.gst-plugins-base
    pkgs.grim
    pkgs.slurp
    pkgs.wl-clipboard
    pkgs.libnotify
    pkgs.gtk3
    pkgs.gtk-layer-shell
    # Offline TTS runtime backends mirrored from nix/package.nix runtimeBins so
    # local diagnostics/tests exercise the same espeak/speech-dispatcher paths.
    # (piper-tts is a Python 3.14 package in nixpkgs and would leak PYTHONPATH
    # into this Python 3.12 dev shell; use the built Nix package to test Piper.)
    pkgs.espeak-ng
    pkgs.speechd
    pkgs.bun # runs tear model tests (tests/tear/*.tear.ts)
    pkgs.nodejs # npm, for @anomaly/tear
    pkgs.file
    pkgs.linuxdeploy
    pkgs.patchelf
  ] ++ runtimeLibs;

  shellHook = ''
    export QT_QPA_PLATFORM="''${QT_QPA_PLATFORM:-wayland;xcb}"
    export PYTHONPATH=${lib.concatStringsSep ":" [
      "${pyPkgs.cryptography}/lib/python3.12/site-packages"
      "${pyPkgs.cffi}/lib/python3.12/site-packages"
      "${pyPkgs.pygobject3}/lib/python3.12/site-packages"
      "${pyPkgs.pycairo}/lib/python3.12/site-packages"
    ]}:$PYTHONPATH
    export QML2_IMPORT_PATH=${pkgs.qt6.qtdeclarative}/lib/qt-6/qml:$QML2_IMPORT_PATH
    export QML_IMPORT_PATH=${pkgs.qt6.qtdeclarative}/lib/qt-6/qml:$QML_IMPORT_PATH
    export QT_PLUGIN_PATH=${lib.concatStringsSep ":" [
      "${pkgs.qt6.qtbase}/lib/qt-6/plugins"
      "${pkgs.qt6.qtdeclarative}/lib/qt-6/plugins"
      "${pkgs.qt6.qtsvg}/lib/qt-6/plugins"
    ]}:$QT_PLUGIN_PATH
    export LD_LIBRARY_PATH=${lib.makeLibraryPath (runtimeLibs ++ appimageLibs)}:$LD_LIBRARY_PATH
    export GST_PLUGIN_SYSTEM_PATH=${lib.makeSearchPath "lib/gstreamer-1.0" [
      pkgs.gst_all_1.gstreamer.out
      pkgs.gst_all_1.gst-plugins-base
      pkgs.pipewire
    ]}:$GST_PLUGIN_SYSTEM_PATH
    export GI_TYPELIB_PATH=${lib.makeSearchPath "lib/girepository-1.0" [
      pkgs.gtk3 pkgs.gtk-layer-shell
      pkgs.glib.out pkgs.pango.out pkgs.gdk-pixbuf
      pkgs.harfbuzz pkgs.at-spi2-core pkgs.libsoup_3
      pkgs.json-glib pkgs.tinysparql
      pkgs.gsettings-desktop-schemas
      pkgs.gobject-introspection
      pkgs.gst_all_1.gstreamer.out
      pkgs.gst_all_1.gst-plugins-base
    ]}:$GI_TYPELIB_PATH

    if [ ! -d .venv ]; then
      echo "Creating .venv ..."
      python -m venv .venv
    fi
  '';
}
