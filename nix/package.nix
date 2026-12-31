{
  lib,
  stdenv,
  config,
  fetchFromGitHub,
  testers,
  python312Packages,
  qt6,
  gtk3,
  gtk-layer-shell,
  gst_all_1,
  pipewire,
  gobject-introspection,
  wrapGAppsNoGuiHook,
  grim,
  slurp,
  wl-clipboard,
  libnotify,
  tesseract,
  espeak-ng,
  speechd,
  piper-tts,
  libx11,
  libxext,
  libxrandr,
  libxfixes,
  libxxf86vm,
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
}:
let
  py = python312Packages;
  pyMl =
    if cudaSupport && !config.cudaSupport && cudaPythonPackages != null then
      cudaPythonPackages
    else
      py;

  # mss loads X11 libs via ctypes at runtime.
  runtimeLdPath =
    lib.optionalString (cudaSupport && cudaPackages != null) (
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
      libx11
      libxext
      libxrandr
      libxfixes
      libxxf86vm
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
  version = "0.3.1";
  pyproject = true;

  src = fetchFromGitHub {
    owner = "AniviaFlome";
    repo = "crescent";
    tag = "v${finalAttrs.version}";
    hash = "sha256-oMoQzYYktmS1YH9PcUHrbvUV992Oz8MuAh3wvdoBSaE=";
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
    qt6.qtsvg
    gtk3
    gtk-layer-shell
    gst_all_1.gstreamer
    gst_all_1.gst-plugins-base
    pipewire
  ];

  # Core runtime: Qt/QML desktop UI, RapidOCR with ONNX Runtime and OpenCV,
  # portal capture, GTK layer-shell overlay bindings, and translations. The
  # optional feature stacks below are selected by flake variants such as
  # #with-argos, #with-dict, #with-tts, #with-hook, #with-manga,
  # #with-tesseract, and #with-cuda, or included together by #full.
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
      --set-default CRESCENT_HOOK_PRELOAD_LIB "$out/lib/crescent/libcrescent_hook.so"
      --set-default CRESCENT_LUNABRIDGE_DIR "$out/share/crescent/lunabridge"
      --unset QT_STYLE_OVERRIDE
      --suffix LD_LIBRARY_PATH : "${runtimeLdPath}"
      --prefix PATH : "${lib.makeBinPath runtimeBins}"
    )
  '';

  doCheck = false;

  passthru.tests.version = testers.testVersion {
    package = finalAttrs.finalPackage;
  };

  meta = {
    description = "Linux-native, OCR-first game translator";
    homepage = "https://github.com/AniviaFlome/crescent";
    changelog = "https://github.com/AniviaFlome/crescent/blob/main/CHANGELOG.md";
    license = lib.licenses.gpl3Only;
    mainProgram = "crescent";
    platforms = lib.platforms.linux;
  };
})
