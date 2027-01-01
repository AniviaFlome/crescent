{
  description = "Crescent — OCR-first Linux game translator";

  nixConfig = {
    extra-substituters = [
      "https://cache.nixos-cuda.org"
    ];
    extra-trusted-public-keys = [
      "cache.nixos-cuda.org:74DUi4Ye579gUqzH4ziL9IyiJBlDpMRn9MBN8oNan9M="
    ];
  };

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    nixpkgs-stable.url = "github:NixOS/nixpkgs/nixos-25.11";
  };

  outputs =
    {
      self,
      nixpkgs,
      nixpkgs-stable,
    }:
    let
      supportedSystems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = nixpkgs.lib.genAttrs supportedSystems;

      overlay =
        final: _prev:
        let
          system = final.stdenv.hostPlatform.system;
          lunabridge = final.callPackage ./nix/lunabridge.nix { };
          onnxruntimeGpu =
            if system == "x86_64-linux" then
              final.callPackage ./nix/onnxruntime-gpu.nix {
                cudaPackages = final.cudaPackages;
              }
            else
              null;
          crescent = final.callPackage ./nix/package.nix {
            inherit lunabridge onnxruntimeGpu;
            cudaPythonPackages = final.python3Packages;
            cudaPackages = final.cudaPackages;
          };
        in
        {
          inherit crescent;
          crescent-lunabridge = lunabridge;
          crescent-with-cuda = crescent.override { cudaSupport = true; };
          crescent-full = crescent.override {
            cudaSupport = true;
            withManga = true;
            withTesseract = true;
            withHook = true;
            withArgos = true;
            withDict = true;
            withTts = true;
          };
        };

      mkPackages =
        system:
        let
          pkgsStable = import nixpkgs-stable { inherit system; };
          pkgsStableCuda = import nixpkgs-stable {
            inherit system;
            config = {
              allowUnfree = true;
              cudaSupport = true;
            };
          };
          # onnxruntime-gpu wheels are selected by CUDA major and Python ABI.
          cudaPackages = pkgsStableCuda.cudaPackages_12;
          onnxruntimeGpu =
            if system == "x86_64-linux" then
              pkgsStableCuda.callPackage ./nix/onnxruntime-gpu.nix {
                python3Packages = pkgsStableCuda.python312Packages;
                inherit cudaPackages;
              }
            else
              null;
          lunabridge = pkgsStable.callPackage ./nix/lunabridge.nix { };
          crescent = pkgsStable.callPackage ./nix/package.nix {
            inherit lunabridge onnxruntimeGpu;
            python3Packages = pkgsStable.python312Packages;
            cudaPythonPackages = pkgsStableCuda.python312Packages;
            inherit cudaPackages;
          };
        in
        {
          default = crescent;
          inherit crescent;
          with-cuda = crescent.override { cudaSupport = true; };
          with-manga = crescent.override { withManga = true; };
          with-tesseract = crescent.override { withTesseract = true; };
          with-hook = crescent.override { withHook = true; };
          with-argos = crescent.override { withArgos = true; };
          with-dict = crescent.override { withDict = true; };
          with-tts = crescent.override { withTts = true; };
          full = crescent.override {
            cudaSupport = true;
            withManga = true;
            withTesseract = true;
            withHook = true;
            withArgos = true;
            withDict = true;
            withTts = true;
          };
          inherit lunabridge;
        };
    in
    {
      overlays = {
        default = overlay;
        crescent = overlay;
      };

      packages = forAllSystems mkPackages;

      apps = forAllSystems (system: {
        default = {
          type = "app";
          program = nixpkgs.lib.getExe self.packages.${system}.default;
        };
      });

      checks = forAllSystems (system:
        let
          pkgsStable = import nixpkgs-stable { inherit system; };
          pkg = self.packages.${system}.default;
          pytest = pkg.overrideAttrs (_: {
            # Checks must exercise the current checkout, not the release
            # tarball that packages.default intentionally pins.
            src = ./.;
            doCheck = true;
            nativeCheckInputs = [
              pkgsStable.python312Packages.pytestCheckHook
              pkgsStable.python312Packages.pyyaml
              pkgsStable.noto-fonts-cjk-sans
            ];
            preCheck = ''
              export QT_QPA_PLATFORM=offscreen
              export CRESCENT_TEST_CJK_FONT=${pkgsStable.noto-fonts-cjk-sans}/share/fonts/opentype/noto-cjk
            '';
          });
          ui-smoke = pkgsStable.runCommand "crescent-ui-smoke" { } ''
            mkdir -p "$TMPDIR/home" "$TMPDIR/config" "$TMPDIR/cache" "$TMPDIR/run"
            export HOME="$TMPDIR/home"
            export XDG_CONFIG_HOME="$TMPDIR/config"
            export XDG_CACHE_HOME="$TMPDIR/cache"
            export XDG_RUNTIME_DIR="$TMPDIR/run"
            export FONTCONFIG_FILE="${pkgsStable.makeFontsConf { fontDirectories = [ pkgsStable.noto-fonts-cjk-sans ]; }}"
            export QT_QPA_PLATFORM=offscreen

            ${pkgsStable.lib.getExe pkg} --version
            engines_out="$(${pkgsStable.lib.getExe pkg} --help-engines)"
            echo "$engines_out"
            echo "$engines_out" | grep -q "gi=True gst=True init=True pipewiresrc=True"
            ${pkgsStable.lib.getExe pkg} --ui-smoke
            touch "$out"
          '';
        in
        {
          default = pytest;
          inherit pytest ui-smoke;
        }
      );

      devShells = forAllSystems (system:
        let
          pkgs = import nixpkgs { inherit system; };
        in
        {
          default = pkgs.callPackage ./nix/shell.nix { };
        }
      );
    };
}
