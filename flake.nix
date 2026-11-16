{
  description = "crescent - OCR-first Linux game translator";

  inputs = {
    # Dev shell: latest unstable (pip-based, no python source builds).
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    # Package: stable channel, fully binary-cached (unstable would build
    # qtwebengine/PySide6 from source, which takes hours).
    nixpkgs-stable.url = "github:NixOS/nixpkgs/nixos-25.11";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, nixpkgs-stable, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = import nixpkgs { inherit system; };
        pkgsStable = import nixpkgs-stable { inherit system; };
        py = pkgs.python312;
        pyPkgs = py.pkgs;
        pyStable = pkgsStable.python312;

        # Runtime libs the Qt/portal stack needs.
        mkRuntimeLibs = p: with p; [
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
        runtimeLibs = mkRuntimeLibs pkgs;
        # Extra libraries the PySide6 wheel links against but does not bundle.
        # linuxdeploy resolves them from LD_LIBRARY_PATH when building the
        # AppImage, so the dev shell must expose them.
        appimageLibs = with pkgs; [
          brotli libpsl nghttp2 nghttp3 ngtcp2 libidn2 libssh2 libunistring
          libb2 pcre2 double-conversion systemd openssl curl util-linux.lib
          libselinux harfbuzz libpng wayland vulkan-loader
        ];

        # Keep build inputs small: no venv/dist caches.
        src = pkgs.lib.cleanSourceWith {
          src = ./.;
          filter = path: type:
            let base = baseNameOf path; in
            !(builtins.elem base [
              ".venv" "dist" "__pycache__" ".pytest_cache" "result" ".git"
            ]);
        };

        mkCrescent = { withManga ? false, runTests ? false }:
          pyStable.pkgs.buildPythonApplication {
            pname = "crescent";
            version = "0.1.0";
            inherit src;
            pyproject = true;

            build-system = [ pyStable.pkgs.setuptools ];

            dependencies = with pyStable.pkgs; [
              pyside6
              pillow
              numpy
              mss
              # OCR + portal backends (optional extras upstream, bundled here)
              rapidocr-onnxruntime
              onnxruntime
              opencv4
              pygobject3
              gst-python
              # QML modules live in qtdeclarative, not in the PySide6 wheel.
              pkgsStable.qt6.qtdeclarative
              pkgsStable.qt6.qtsvg
            ] ++ pkgsStable.lib.optionals withManga [
              manga-ocr
              torch
            ];

            nativeBuildInputs = [ pkgsStable.makeWrapper ];
            nativeCheckInputs = pkgsStable.lib.optionals runTests [ pyStable.pkgs.pytestCheckHook ];
            doCheck = runTests;
            # The QML smoke test needs the Qt Quick modules and a headless
            # platform in the build sandbox.
            preCheck = pkgsStable.lib.optionalString runTests ''
              export QT_QPA_PLATFORM=offscreen
              export QT_QUICK_BACKEND=software
              export QML_DISABLE_DISK_CACHE=1
              export QML2_IMPORT_PATH=${pkgsStable.qt6.qtdeclarative}/lib/qt-6/qml
              export QML_IMPORT_PATH=${pkgsStable.qt6.qtdeclarative}/lib/qt-6/qml
            '';
            # We wrap manually below; qtPreHook would otherwise demand wrapQtAppsHook.
            dontWrapQtApps = true;

            # Compiled binaries carry absolute rpaths, but mss loads libX11
            # through ctypes at runtime, which needs LD_LIBRARY_PATH.
            postFixup = ''
              wrapProgram $out/bin/crescent \
                --set-default QT_QPA_PLATFORM wayland \
                --set-default QT_QUICK_CONTROLS_STYLE Basic \
                --unset QT_STYLE_OVERRIDE \
                --prefix QML2_IMPORT_PATH : ${pkgsStable.qt6.qtdeclarative}/lib/qt-6/qml \
                --prefix QML_IMPORT_PATH : ${pkgsStable.qt6.qtdeclarative}/lib/qt-6/qml \
                --prefix QT_PLUGIN_PATH : ${pkgsStable.qt6.qtbase}/lib/qt-6/plugins:${pkgsStable.qt6.qtdeclarative}/lib/qt-6/plugins:${pkgsStable.qt6.qtsvg}/lib/qt-6/plugins \
                --prefix LD_LIBRARY_PATH : ${pkgsStable.lib.makeLibraryPath [
                  pkgsStable.xorg.libX11 pkgsStable.xorg.libXext
                  pkgsStable.xorg.libXrandr pkgsStable.xorg.libXfixes
                  pkgsStable.xorg.libXxf86vm
                  pkgsStable.gtk3 pkgsStable.gtk-layer-shell
                ]} \
                --prefix GI_TYPELIB_PATH : ${pkgsStable.lib.makeSearchPath "lib/girepository-1.0" [
                  pkgsStable.gtk3 pkgsStable.gtk-layer-shell
                  pkgsStable.glib.out pkgsStable.pango.out pkgsStable.gdk-pixbuf
                  pkgsStable.harfbuzz pkgsStable.at-spi2-core pkgsStable.libsoup_3
                  pkgsStable.json-glib pkgsStable.tinysparql
                  pkgsStable.gsettings-desktop-schemas
                  pkgsStable.gobject-introspection
                ]} \
                --prefix PATH : ${pkgsStable.lib.makeBinPath [ pkgsStable.grim pkgsStable.slurp ]}
            '';

            meta = with pkgsStable.lib; {
              description = "OCR-first Linux game translator (LunaTranslator alternative)";
              license = licenses.gpl3Only;
              mainProgram = "crescent";
              platforms = platforms.linux;
            };
          };

        crescent = mkCrescent { };
      in {
        packages.default = crescent;
        packages.crescent = crescent;
        # MangaOCR fallback needs torch; opt in to keep the default closure small.
        packages.with-manga = mkCrescent { withManga = true; };

        checks.default = mkCrescent { runTests = true; };

        apps.default = {
          type = "app";
          program = "${crescent}/bin/crescent";
        };

        # Plain python + pip wheels for development.
        devShells.default = pkgs.mkShell {
          buildInputs = [
            py
            pyPkgs.pip
            pyPkgs.virtualenv
            pkgs.qt6.qtbase
            pkgs.qt6.qtwayland
            pkgs.qt6.qtdeclarative
            pkgs.qt6.qtsvg
            pkgs.xdg-desktop-portal
            pkgs.xdg-desktop-portal-gtk
            pkgs.xdg-desktop-portal-gnome
            pkgs.pipewire
            pkgs.gst_all_1.gstreamer
            pkgs.gst_all_1.gst-plugins-base
            pkgs.grim
            pkgs.slurp
            pkgs.gtk3
            pkgs.gtk-layer-shell
            pkgs.file
            pkgs.linuxdeploy
            pkgs.patchelf
            # Ollama is runtime-only, user-managed. Do NOT add hard dep that auto-starts it.
            # Uncomment if you want it in shell:
            # pkgs.ollama
          ] ++ runtimeLibs;
          shellHook = ''
            export QT_QPA_PLATFORM=wayland
            export QML2_IMPORT_PATH=${pkgs.qt6.qtdeclarative}/lib/qt-6/qml:$QML2_IMPORT_PATH
            export QML_IMPORT_PATH=${pkgs.qt6.qtdeclarative}/lib/qt-6/qml:$QML_IMPORT_PATH
            export QT_PLUGIN_PATH=${pkgs.qt6.qtbase}/lib/qt-6/plugins:${pkgs.qt6.qtdeclarative}/lib/qt-6/plugins:${pkgs.qt6.qtsvg}/lib/qt-6/plugins:$QT_PLUGIN_PATH
            export LD_LIBRARY_PATH=${pkgs.lib.makeLibraryPath (runtimeLibs ++ appimageLibs)}:$LD_LIBRARY_PATH
            export GI_TYPELIB_PATH=${pkgs.lib.makeSearchPath "lib/girepository-1.0" [ pkgs.gtk3 pkgs.gtk-layer-shell pkgs.glib.out pkgs.pango.out pkgs.gdk-pixbuf pkgs.harfbuzz pkgs.at-spi2-core pkgs.libsoup_3 pkgs.json-glib pkgs.tinysparql pkgs.gsettings-desktop-schemas pkgs.gobject-introspection ]}:$GI_TYPELIB_PATH
            echo "crescent dev shell (python312 + pip)."
            echo "Ollama is external: start it yourself with 'ollama serve'."
            if [ ! -d .venv ]; then
              echo "Creating .venv ..."
              python -m venv .venv
            fi
            echo "Activate with: source .venv/bin/activate"
            echo "Then: pip install -e '.[ocr,portal,dev]'"
            echo "Run: python -m crescent"
          '';
        };
      });
}
