# Crescent 0.2.0 verification

Release verification covered the fast pytest suite, ruff, QML smoke, CLI
smoke, Nix flake evaluation, Nix package and sandbox checks, benchmark budgets,
short soak, release workflow YAML, Flatpak manifest validation, and AppImage
script checks.

Flatpak bundle and AppImage builds were not run where the required tools or
GNOME runtime were unavailable. User-facing changes are listed in
[CHANGELOG.md](../CHANGELOG.md).
