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
      buildId = self.dirtyShortRev or self.shortRev or "nogit";

      overlay =
        final: _prev:
        let
          pkgsFor = self.packages.${final.stdenv.hostPlatform.system};
        in
        {
          inherit (pkgsFor) crescent;
          crescent-lunabridge = pkgsFor.lunabridge;
          crescent-with-cuda = pkgsFor.with-cuda;
          crescent-full = pkgsFor.full;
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
          onnxruntimeGpu =
            if system == "x86_64-linux" then
              pkgsStableCuda.callPackage ./nix/onnxruntime-gpu.nix { }
            else
              null;
          lunabridge = pkgsStable.callPackage ./nix/lunabridge.nix { };
          releaseSrc = pkgsStable.fetchFromGitHub {
            owner = "AniviaFlome";
            repo = "crescent";
            tag = "v0.3.0";
            hash = "sha256-I2IdkqRgzWNMVJ5TB/JqO4ABEY07DTsk+ystNxRXiV4=";
          };
          crescent = pkgsStable.callPackage ./nix/package.nix {
            inherit buildId lunabridge onnxruntimeGpu;
            src = releaseSrc;
            cudaPythonPackages = pkgsStableCuda.python312Packages;
            inherit (pkgsStableCuda) cudaPackages;
          };
          dev = crescent.override { src = null; };
        in
        {
          default = crescent;
          inherit crescent dev;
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
          pkg = self.packages.${system}.dev;
        in
        {
          default = pkg.passthru.tests.pytest;
          inherit (pkg.passthru.tests) pytest ui-smoke;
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
