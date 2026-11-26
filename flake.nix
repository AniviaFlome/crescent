{
  description = "crescent - OCR-first Linux game translator";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    nixpkgs-stable.url = "github:NixOS/nixpkgs/nixos-25.11";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, nixpkgs-stable, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = import nixpkgs { inherit system; };
        pkgsStable = import nixpkgs-stable { inherit system; };
        # Lazily evaluated only when withCuda = true (keeps default closure free & CPU-only).
        pkgsStableCuda = import nixpkgs-stable {
          inherit system;
          config = {
            allowUnfree = true;
            cudaSupport = true;
          };
        };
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
        appimageLibs = with pkgs; [
          brotli libpsl nghttp2 nghttp3 ngtcp2 libidn2 libssh2 libunistring
          libb2 pcre2 double-conversion systemd openssl curl util-linux.lib
          libselinux harfbuzz libpng wayland vulkan-loader
        ];

        src = pkgs.lib.cleanSourceWith {
          src = ./.;
          filter = path: type:
            let base = baseNameOf path; in
            !(builtins.elem base [
              ".venv" "dist" "__pycache__" ".pytest_cache" "result" ".git" ".github"
            ]);
        };

        mkCrescent = pkgsStable.lib.makeOverridable (
          {
            withManga ? false,
            withCuda ? false,
            withTesseract ? false,
            withHook ? false,
            runTests ? false,
          }:
          let
            pyCuda = pkgsStableCuda.python312.pkgs;
            onnxruntimePkg = if withCuda then pyCuda.onnxruntime else pyStable.pkgs.onnxruntime;
            mangaPkgs =
              if withCuda then [ pyCuda.manga-ocr pyCuda.torch ]
              else [ pyStable.pkgs.manga-ocr pyStable.pkgs.torch ];
            fontsConf = pkgsStable.writeText "crescent-fonts.conf" ''
              <?xml version="1.0"?>
              <!DOCTYPE fontconfig SYSTEM "fonts.dtd">
              <fontconfig>
                <include>${pkgsStable.fontconfig.out}/etc/fonts/conf.d</include>
                <dir>/run/current-system/sw/share/X11/fonts</dir>
                <dir>/usr/share/fonts</dir>
                <dir>/usr/local/share/fonts</dir>
                <dir>~/.local/share/fonts</dir>
                <dir>~/.fonts</dir>
                <cachedir>~/.cache/fontconfig</cachedir>
              </fontconfig>
            '';
          in
          pyStable.pkgs.buildPythonApplication {
            pname = "crescent";
            version = "0.1.0";
            inherit src;
            pyproject = true;

            build-system = [ pyStable.pkgs.setuptools ];

            dependencies = (with pyStable.pkgs; [
              pyside6
              pillow
              numpy
              mss
              cryptography
              rapidocr-onnxruntime
              onnxruntimePkg
              opencv4
              pygobject3
              pycairo
              gst-python
              pkgsStable.qt6.qtdeclarative
              pkgsStable.qt6.qtsvg
              pkgsStable.gst_all_1.gstreamer.out
              pkgsStable.gst_all_1.gst-plugins-base
              pkgsStable.pipewire
            ]) ++ pkgsStable.lib.optionals withManga mangaPkgs
               ++ pkgsStable.lib.optionals withHook [ pyStable.pkgs.frida-python ];

            nativeBuildInputs = [ pkgsStable.makeWrapper ];
            nativeCheckInputs = pkgsStable.lib.optionals runTests [
              pyStable.pkgs.pytestCheckHook
              pkgsStable.noto-fonts-cjk-sans
            ];
            doCheck = runTests;
            preCheck = pkgsStable.lib.optionalString runTests ''
              export QT_QPA_PLATFORM=offscreen
              export QT_QUICK_BACKEND=software
              export QML_DISABLE_DISK_CACHE=1
              export QML2_IMPORT_PATH=${pkgsStable.qt6.qtdeclarative}/lib/qt-6/qml
              export QML_IMPORT_PATH=${pkgsStable.qt6.qtdeclarative}/lib/qt-6/qml
              # VN end-to-end OCR test: where to find a CJK font for
              # rendering JP textbox text (fontconfig is absent in the
              # sandbox, so hand the test the store path directly).
              export CRESCENT_TEST_CJK_FONT=${pkgsStable.noto-fonts-cjk-sans}/share/fonts/opentype/noto-cjk
            '';

            dontWrapQtApps = true;

            postInstall = ''
              mkdir -p $out/lib/crescent
              ${pkgsStable.stdenv.cc}/bin/cc -shared -fPIC -O2 csrc/crescent_hook_preload.c -ldl -pthread -o $out/lib/crescent/libcrescent_hook.so
              mkdir -p $out/share/applications $out/share/icons/hicolor/scalable/apps
              cp ${./assets/crescent.svg} $out/share/icons/hicolor/scalable/apps/crescent.svg
              cat > $out/share/applications/crescent.desktop <<EOF
              [Desktop Entry]
              Type=Application
              Name=Crescent
              Comment=Linux LunaTranslator alternative (OCR-first)
              Exec=crescent
              Icon=crescent
              Categories=Utility;
              StartupWMClass=crescent
              EOF
            '';

            postFixup = ''
              wrapProgram $out/bin/crescent \
                --set-default QT_QPA_PLATFORM wayland \
                --set-default QT_QUICK_CONTROLS_STYLE Basic \
                --set-default CRESCENT_HOOK_PRELOAD_LIB $out/lib/crescent/libcrescent_hook.so \
                --set CRESCENT_BUILD_ID ${(self.dirtyShortRev or self.shortRev or "nogit")} \
                --unset QT_STYLE_OVERRIDE \
                --set FONTCONFIG_FILE ${fontsConf} \
                --prefix QML2_IMPORT_PATH : ${pkgsStable.qt6.qtdeclarative}/lib/qt-6/qml \
                --prefix QML_IMPORT_PATH : ${pkgsStable.qt6.qtdeclarative}/lib/qt-6/qml \
                --prefix QT_PLUGIN_PATH : ${pkgsStable.qt6.qtbase}/lib/qt-6/plugins:${pkgsStable.qt6.qtdeclarative}/lib/qt-6/plugins:${pkgsStable.qt6.qtsvg}/lib/qt-6/plugins \
                --prefix GST_PLUGIN_SYSTEM_PATH : ${pkgsStable.lib.makeSearchPath "lib/gstreamer-1.0" [
                  pkgsStable.gst_all_1.gstreamer.out
                  pkgsStable.gst_all_1.gst-plugins-base
                  pkgsStable.pipewire
                ]} \
                --prefix LD_LIBRARY_PATH : ${pkgsStable.lib.optionalString withCuda "/run/opengl-driver/lib:"}${pkgsStable.lib.makeLibraryPath [
                  pkgsStable.xorg.libX11 pkgsStable.xorg.libXext
                  pkgsStable.xorg.libXrandr pkgsStable.xorg.libXfixes
                  pkgsStable.xorg.libXxf86vm
                  pkgsStable.gtk3 pkgsStable.gtk-layer-shell
                  pkgsStable.gst_all_1.gstreamer.out
                  pkgsStable.gst_all_1.gst-plugins-base
                  pkgsStable.pipewire
                ]} \
                --prefix GI_TYPELIB_PATH : ${pkgsStable.lib.makeSearchPath "lib/girepository-1.0" [
                  pkgsStable.gtk3 pkgsStable.gtk-layer-shell
                  pkgsStable.glib.out pkgsStable.pango.out pkgsStable.gdk-pixbuf
                  pkgsStable.harfbuzz pkgsStable.at-spi2-core pkgsStable.libsoup_3
                  pkgsStable.json-glib pkgsStable.tinysparql
                  pkgsStable.gsettings-desktop-schemas
                  pkgsStable.gobject-introspection
                  pkgsStable.gst_all_1.gstreamer.out
                  pkgsStable.gst_all_1.gst-plugins-base
                ]} \
                --prefix XDG_DATA_DIRS : $out/share \
                --prefix PATH : ${pkgsStable.lib.makeBinPath (
                  [ pkgsStable.grim pkgsStable.slurp pkgsStable.wl-clipboard pkgsStable.libnotify ]
                  ++ pkgsStable.lib.optionals withTesseract [ pkgsStable.tesseract ]
                )}
            '';

            meta = with pkgsStable.lib; {
              description = "OCR-first Linux game translator (LunaTranslator alternative)";
              homepage = "https://github.com/AniviaFlome/crescent";
              changelog = "https://github.com/AniviaFlome/crescent/blob/main/CHANGELOG.md";
              license = licenses.gpl3Only;
              mainProgram = "crescent";
              platforms = platforms.linux;
            };
          });

        crescent = mkCrescent { };
      in {
        packages.default = crescent;
        packages.crescent = crescent;
        packages.with-cuda = mkCrescent { withCuda = true; };
        packages.with-manga = mkCrescent { withManga = true; };
        packages.with-tesseract = mkCrescent { withTesseract = true; };
        packages.with-hook = mkCrescent { withHook = true; };
        packages.full = mkCrescent {
          withCuda = true;
          withManga = true;
          withTesseract = true;
          withHook = true;
        };
        packages.lunabridge = pkgsStable.runCommand "crescent-lunabridge" {
          src = ./csrc/crescent_lunabridge.c;
        } ''
          mkdir -p $out/share/crescent/lunabridge
          ${pkgsStable.pkgsCross.mingw32.stdenv.cc}/bin/i686-w64-mingw32-gcc -O2 -Wall -Wextra \
            -L${pkgsStable.pkgsCross.mingw32.windows.mcfgthreads}/lib \
            $src -o $out/share/crescent/lunabridge/crescent-lunabridge32.exe
          ${pkgsStable.pkgsCross.mingwW64.stdenv.cc}/bin/x86_64-w64-mingw32-gcc -O2 -Wall -Wextra \
            -L${pkgsStable.pkgsCross.mingwW64.windows.mcfgthreads}/lib \
            $src -o $out/share/crescent/lunabridge/crescent-lunabridge64.exe
        '';

        checks.default = mkCrescent { runTests = true; };

        apps.default = {
          type = "app";
          program = "${crescent}/bin/crescent";
        };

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
          ] ++ runtimeLibs;
          shellHook = ''
            export QT_QPA_PLATFORM=wayland
            export PYTHONPATH=${pyPkgs.cryptography}/lib/python3.12/site-packages:${pyPkgs.cffi}/lib/python3.12/site-packages:${pkgs.python312Packages.pygobject3}/lib/python3.12/site-packages:$PYTHONPATH
            export QML2_IMPORT_PATH=${pkgs.qt6.qtdeclarative}/lib/qt-6/qml:$QML2_IMPORT_PATH
            export QML_IMPORT_PATH=${pkgs.qt6.qtdeclarative}/lib/qt-6/qml:$QML_IMPORT_PATH
            export QT_PLUGIN_PATH=${pkgs.qt6.qtbase}/lib/qt-6/plugins:${pkgs.qt6.qtdeclarative}/lib/qt-6/plugins:${pkgs.qt6.qtsvg}/lib/qt-6/plugins:$QT_PLUGIN_PATH
            export LD_LIBRARY_PATH=${pkgs.lib.makeLibraryPath (runtimeLibs ++ appimageLibs)}:$LD_LIBRARY_PATH
            export GST_PLUGIN_SYSTEM_PATH=${pkgs.lib.makeSearchPath "lib/gstreamer-1.0" [ pkgs.gst_all_1.gstreamer.out pkgs.gst_all_1.gst-plugins-base pkgs.pipewire ]}:$GST_PLUGIN_SYSTEM_PATH
            export GI_TYPELIB_PATH=${pkgs.lib.makeSearchPath "lib/girepository-1.0" [ pkgs.gtk3 pkgs.gtk-layer-shell pkgs.glib.out pkgs.pango.out pkgs.gdk-pixbuf pkgs.harfbuzz pkgs.at-spi2-core pkgs.libsoup_3 pkgs.json-glib pkgs.tinysparql pkgs.gsettings-desktop-schemas pkgs.gobject-introspection pkgs.gst_all_1.gstreamer.out pkgs.gst_all_1.gst-plugins-base ]}:$GI_TYPELIB_PATH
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
