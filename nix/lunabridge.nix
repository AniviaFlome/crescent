{
  lib,
  runCommand,
  pkgsCross,
}:
let
  pyproject = fromTOML (builtins.readFile ../pyproject.toml);
  src = lib.fileset.toSource {
    root = ../.;
    fileset = ../csrc/crescent_lunabridge.c;
  };
  mingw32 = pkgsCross.mingw-msvcrt-i686 or pkgsCross.mingw32;
  mingw64 = pkgsCross.mingw-msvcrt-x86_64 or pkgsCross.mingwW64;
in
runCommand "crescent-lunabridge-${pyproject.project.version}"
  {
    inherit src;
    meta = {
      description = "Windows MinGW bridge executables for Crescent Wine/Proton LunaHook";
      homepage = pyproject.project.urls.Homepage;
      license = lib.licenses.gpl3Only;
      platforms = lib.platforms.linux;
    };
  }
  ''
    mkdir -p "$out/share/crescent/lunabridge"
    ${mingw32.stdenv.cc}/bin/i686-w64-mingw32-gcc -O2 -Wall -Wextra \
      -L${mingw32.windows.mcfgthreads}/lib \
      "$src/csrc/crescent_lunabridge.c" \
      -o "$out/share/crescent/lunabridge/crescent-lunabridge32.exe"
    ${mingw64.stdenv.cc}/bin/x86_64-w64-mingw32-gcc -O2 -Wall -Wextra \
      -L${mingw64.windows.mcfgthreads}/lib \
      "$src/csrc/crescent_lunabridge.c" \
      -o "$out/share/crescent/lunabridge/crescent-lunabridge64.exe"
  ''
