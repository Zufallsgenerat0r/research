#!/usr/bin/env bash
# Extract subtitles from a YouTube video with yt-dlp and emit clean plain text.
#
#   ./get_subs.sh <youtube-url-or-id> [lang]
#
# Prefers real (human/uploader) subtitles and falls back to YouTube's
# auto-generated captions. Writes <id>.<lang>.vtt (raw) and <id>.<lang>.txt
# (de-duplicated plain text suitable for summarizing).
set -euo pipefail

URL="${1:?usage: get_subs.sh <youtube-url-or-id> [lang]}"
LANG="${2:-en}"
OUT="${OUTDIR:-.}"

mkdir -p "$OUT"

# --write-subs  : uploader-provided subtitles
# --write-auto-subs : ASR captions, used when no real subs exist
# --skip-download : we only want the text track, not the video
yt-dlp \
  --skip-download \
  --write-subs --write-auto-subs \
  --sub-langs "${LANG}.*,${LANG}" \
  --sub-format "vtt/srt/best" \
  --convert-subs vtt \
  --restrict-filenames \
  -o "${OUT}/%(id)s.%(ext)s" \
  "$URL"

shopt -s nullglob
for f in "${OUT}"/*."${LANG}"*.vtt; do
  python3 "$(dirname "$0")/vtt_to_text.py" "$f" > "${f%.vtt}.txt"
  echo "wrote ${f%.vtt}.txt"
done
