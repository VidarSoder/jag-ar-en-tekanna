#!/usr/bin/env bash
# The sites' display font, Instrument Serif (SIL Open Font License 1.1), cut down to the
# characters Swedish text and our numbers need, as WOFF2 in web-shell/site/fonts/ (with its
# licence). Needs fontTools (SeeKopp's training venv has it).
#   bash web-shell/building/make-fonts.sh <folder with InstrumentSerif-Regular.ttf, -Italic.ttf, OFL.txt>
# The files: https://github.com/google/fonts/tree/main/ofl/instrumentserif
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$1"; OUT="$HERE/../site/fonts"
PY="$HERE/../../mug-from-photo/training/.venv/bin/python"
mkdir -p "$OUT"
for style in Regular Italic; do
  "$PY" -m fontTools.subset "$SRC/InstrumentSerif-$style.ttf" --flavor=woff2 --layout-features='kern,liga' \
    --unicodes="U+0020-007E,U+00A0-00FF,U+2013-2014,U+2018-201E,U+2026" --output-file="$OUT/instrument-serif-$(echo $style | tr A-Z a-z).woff2"
done
cp "$SRC/OFL.txt" "$OUT/OFL.txt"
ls -l "$OUT"
