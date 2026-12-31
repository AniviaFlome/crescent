"""PyInstaller entry wrapper so crescent.__main__ runs inside its package."""
from crescent.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
