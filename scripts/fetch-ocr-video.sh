#!/usr/bin/env bash
# Download the ~11 minute Ace Attorney gameplay clip used by
# tests/test_ocr_video.py. The video is gitignored; re-run is a no-op.
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="tests/fixtures/media"
OUT="$DEST/ace_attorney_ocr"
URL="https://www.youtube.com/watch?v=NbDjVY-lOlA"
mkdir -p "$DEST"
if [ -s "$OUT.mp4" ]; then
  echo "Already downloaded: $OUT.mp4"
  exit 0
fi
command -v yt-dlp >/dev/null 2>&1 || {
  echo "yt-dlp not found; install it (nix shell nixpkgs#yt-dlp)" >&2
  exit 1
}
# Format 18: 360p progressive mp4 (~30 MB) — the DASH 720p streams
# require po-tokens here (403); frames are upscaled 2x before OCR.
yt-dlp --no-cache-dir --no-playlist -f 18 --no-part \
  -o "$OUT.%(ext)s" "$URL"
ls -lh "$DEST"/ace_attorney_ocr.*
