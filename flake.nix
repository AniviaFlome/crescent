{
  description = "Crescent — OCR-first Linux game translator";

  nixConfig = {
    extra-substituters = [ "https://cache.nixos-cuda.org" ];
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
      buildId = self.dirtyShortRev or self.shortRev or "nogit";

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
          onnxruntimeGpu =
            if system == "x86_64-linux" then
              pkgsStableCuda.callPackage ./nix/onnxruntime-gpu.nix { }
            else
              null;
          lunabridge = pkgsStable.callPackage ./nix/lunabridge.nix { };
          crescent = pkgsStable.callPackage ./nix/package.nix {
            inherit buildId lunabridge onnxruntimeGpu;
            cudaPythonPackages = pkgsStableCuda.python312Packages;
            cudaPackages = pkgsStableCuda.cudaPackages;
          };
        in
        {
          # Default: portal/GTK layer-shell/OCR core + lunabridge exes +
          # compiled Qt translations. Optionals are opt-in overrides below.
          default = crescent;
          inherit crescent;
          with-cuda = crescent.override { cudaSupport = true; };
          with-manga = crescent.override { withManga = true; };
          with-tesseract = crescent.override { withTesseract = true; };
          with-hook = crescent.override { withHook = true; };
          # Offline translation provider (Argos Translate).
          with-argos = crescent.override { withArgos = true; };
          # Offline Japanese dictionary tokenizer/furigana (fugashi + unidic-lite).
          with-dict = crescent.override { withDict = true; };
          # Online TTS provider (edge-tts); offline espeak/speechd/piper stay core.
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
      overlays.default = final: _prev: {
        crescent-lunabridge = final.callPackage ./nix/lunabridge.nix { };
        crescent = final.callPackage ./nix/package.nix {
          inherit buildId;
          lunabridge = final.crescent-lunabridge;
        };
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
          pkg = self.packages.${system}.default;
        in
        {
          default = pkg.passthru.tests.pytest;
          pytest = pkg.passthru.tests.pytest;
          ui-smoke = pkg.passthru.tests.ui-smoke;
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
