{
  lib,
  stdenv,
  config,
  runCommand,
  writeText,
  python312Packages,
  qt6,
  gtk3,
  gtk-layer-shell,
  gst_all_1,
  pipewire,
  gobject-introspection,
  wrapGAppsNoGuiHook,
  makeFontsConf,
  fontconfig,
  grim,
  slurp,
  wl-clipboard,
  libnotify,
  tesseract,
  espeak-ng,
  speechd,
  piper-tts,
  xorg,
  noto-fonts-cjk-sans,
  lunabridge,
  cudaSupport ? config.cudaSupport,
  withManga ? false,
  withTesseract ? false,
  withHook ? false,
  withArgos ? false,
  withDict ? false,
  withTts ? false,
  cudaPythonPackages ? null,
  cudaPackages ? null,
  onnxruntimeGpu ? null,
  buildId ? "nogit",
}:
let
  pyproject = fromTOML (builtins.readFile ../pyproject.toml);

  py = python312Packages;
  pyMl =
    if cudaSupport && !config.cudaSupport && cudaPythonPackages != null then
      cudaPythonPackages
    else
      py;

  # Point fontconfig at the version-matched nix conf.d plus host font dirs
  # instead of parsing host /etc/fonts/conf.d (newer syntax spams warnings).
  fontsConf = writeText "crescent-fonts.conf" ''
    <?xml version="1.0"?>
    <!DOCTYPE fontconfig SYSTEM "fonts.dtd">
    <fontconfig>
      <include>${fontconfig.out}/etc/fonts/conf.d</include>
      <dir>/run/current-system/sw/share/X11/fonts</dir>
      <dir>/usr/share/fonts</dir>
      <dir>/usr/local/share/fonts</dir>
      <dir>~/.local/share/fonts</dir>
      <dir>~/.fonts</dir>
      <cachedir>~/.cache/fontconfig</cachedir>
    </fontconfig>
  '';

  # mss loads X11 libs via ctypes at runtime; always include host OpenGL/CUDA driver path.
  runtimeLdPath =
    "/run/opengl-driver/lib:"
    + lib.optionalString (cudaSupport && cudaPackages != null) (
      lib.makeLibraryPath [
        cudaPackages.cuda_cudart
        cudaPackages.libcublas
        cudaPackages.cudnn
        cudaPackages.libcufft
        cudaPackages.libcurand
        cudaPackages.cuda_nvrtc
      ]
      + ":"
    )
    + lib.makeLibraryPath [
      xorg.libX11
      xorg.libXext
      xorg.libXrandr
      xorg.libXfixes
      xorg.libXxf86vm
    ];

  runtimeBins =
    [
      grim
      slurp
      wl-clipboard
      libnotify
      espeak-ng
      speechd
      piper-tts
    ]
    ++ lib.optionals withTesseract [ tesseract ];
in
py.buildPythonApplication (finalAttrs: {
  pname = "crescent";
  version = pyproject.project.version;
  pyproject = true;

  src = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ../pyproject.toml
      ../README.md
      ../LICENSE
      ../src
      ../csrc/crescent_hook_preload.c
      ../csrc/crescent_lunabridge.c
      ../assets
      ../tests
      ../packaging
      ../scripts/benchmark.py
      ../scripts/build-appimage.sh
      ../scripts/build-flatpak.sh
      ../scripts/build-translations.sh
      ../.github
    ];
  };

  build-system = [ py.setuptools ];

  nativeBuildInputs = [
    gobject-introspection
    qt6.wrapQtAppsHook
    qt6.qttools
    wrapGAppsNoGuiHook
  ];

  buildInputs = [
    qt6.qtbase
    qt6.qtwayland
    qt6.qtdeclarative
    qt6.qtsvg
    gtk3
    gtk-layer-shell
    gst_all_1.gstreamer
    gst_all_1.gst-plugins-base
    pipewire
  ];

  # Core runtime: Qt/QML desktop UI, OCR (RapidOCR + ONNX Runtime/OpenCV CPU),
  # portal capture/GTK layer-shell overlay bindings, and translations.  The
  # optional feature stacks below are selected by the flake variants
  # (#with-argos offline, #with-dict tokenizer/furigana, #with-tts online TTS,
  # #with-hook Frida, #with-manga, #with-tesseract, #with-cuda) or included
  # together by #full.
  dependencies =
    [
      py.pyside6
      py.pillow
      py.numpy
      py.mss
      py.cryptography
      py.rapidocr-onnxruntime
      (if cudaSupport && onnxruntimeGpu != null then onnxruntimeGpu else pyMl.onnxruntime)
      py.opencv4
      py.filelock
      py.fsspec
      py.pygobject3
      py.pycairo
    ]
    ++ lib.optionals withManga [
      pyMl.manga-ocr
      pyMl.torch
    ]
    ++ lib.optionals withHook [
      py.frida-python
    ]
    ++ lib.optionals withArgos [
      py.argostranslate
    ]
    ++ lib.optionals withDict [
      py.fugashi
      py.unidic-lite
    ]
    ++ lib.optionals withTts [
      py.edge-tts
    ];

  # Compile Qt .ts catalogs into .qm before setuptools packages src/crescent;
  # build-translations.sh keeps committed .qm catalogs when lrelease is absent.
  preBuild = ''
    bash scripts/build-translations.sh
  '';

  postBuild = ''
    ${stdenv.cc.targetPrefix}cc -shared -fPIC -O2 \
      csrc/crescent_hook_preload.c -ldl -pthread -o libcrescent_hook.so
  '';

  postInstall = ''
    install -Dm755 libcrescent_hook.so $out/lib/crescent/libcrescent_hook.so
    install -Dm755 ${lunabridge}/share/crescent/lunabridge/crescent-lunabridge32.exe \
      $out/share/crescent/lunabridge/crescent-lunabridge32.exe
    install -Dm755 ${lunabridge}/share/crescent/lunabridge/crescent-lunabridge64.exe \
      $out/share/crescent/lunabridge/crescent-lunabridge64.exe
    install -Dm644 assets/crescent.svg $out/share/icons/hicolor/scalable/apps/crescent.svg
    install -Dm644 assets/crescent.desktop $out/share/applications/io.github.aniviaflome.Crescent.desktop
    install -Dm644 assets/io.github.aniviaflome.Crescent.metainfo.xml $out/share/metainfo/io.github.aniviaflome.Crescent.metainfo.xml
    install -d $out/share/crescent/translations
    install -m644 src/crescent/translations/*.qm $out/share/crescent/translations/
  '';

  # Avoid double-wrapping: merge Qt + GApps wrapper args into wrapPythonPrograms.
  dontWrapQtApps = true;
  dontWrapGApps = true;

  preFixup = ''
    makeWrapperArgs+=(
      "''${gappsWrapperArgs[@]}"
      "''${qtWrapperArgs[@]}"
      --set-default QT_QPA_PLATFORM "wayland;xcb"
      # GPU/RHI rendering is the GUI default (ui/app.py selects software only
      # as an offscreen/CI/no-GPU fallback or via CRESCENT_RENDER_BACKEND).
      --set-default QT_QUICK_CONTROLS_STYLE Basic
      --set-default CRESCENT_HOOK_PRELOAD_LIB "$out/lib/crescent/libcrescent_hook.so"
      --set-default CRESCENT_LUNABRIDGE_DIR "$out/share/crescent/lunabridge"
      --set-default FONTCONFIG_FILE "${fontsConf}"
      --set CRESCENT_BUILD_ID "${buildId}"
      --unset QT_STYLE_OVERRIDE
      --prefix LD_LIBRARY_PATH : "${runtimeLdPath}"
      --prefix XDG_DATA_DIRS : "$out/share"
      --prefix PATH : "${lib.makeBinPath runtimeBins}"
    )
  '';

  doCheck = false;

  passthru.tests = {
    pytest = finalAttrs.finalPackage.overrideAttrs (_: {
      doCheck = true;
      nativeCheckInputs = [
        py.pytestCheckHook
        py.pyyaml
        noto-fonts-cjk-sans
      ];
      preCheck = ''
        export QT_QPA_PLATFORM=offscreen
        export QT_QUICK_BACKEND=software
        export QML_DISABLE_DISK_CACHE=1
        export QML2_IMPORT_PATH=${qt6.qtdeclarative}/lib/qt-6/qml
        export QML_IMPORT_PATH=${qt6.qtdeclarative}/lib/qt-6/qml
        export CRESCENT_TEST_CJK_FONT=${noto-fonts-cjk-sans}/share/fonts/opentype/noto-cjk
      '';
    });

    ui-smoke = runCommand "crescent-ui-smoke" { } ''
      mkdir -p "$TMPDIR/home" "$TMPDIR/config" "$TMPDIR/cache" "$TMPDIR/run"
      export HOME="$TMPDIR/home"
      export XDG_CONFIG_HOME="$TMPDIR/config"
      export XDG_CACHE_HOME="$TMPDIR/cache"
      export XDG_RUNTIME_DIR="$TMPDIR/run"
      export FONTCONFIG_FILE="${makeFontsConf { fontDirectories = [ noto-fonts-cjk-sans ]; }}"
      export QT_QPA_PLATFORM=offscreen
      export QT_QUICK_BACKEND=software
      export QML_DISABLE_DISK_CACHE=1

      ${lib.getExe finalAttrs.finalPackage} --version
      engines_out="$(${lib.getExe finalAttrs.finalPackage} --help-engines)"
      echo "$engines_out"
      echo "$engines_out" | grep -q "gi=True gst=True init=True pipewiresrc=True"
      ${lib.getExe finalAttrs.finalPackage} --ui-smoke
      touch "$out"
    '';
  };

  meta = {
    description = pyproject.project.description;
    homepage = pyproject.project.urls.Homepage;
    changelog = pyproject.project.urls.Changelog;
    license = lib.licenses.gpl3Only;
    mainProgram = "crescent";
    platforms = lib.platforms.linux;
  };
})
