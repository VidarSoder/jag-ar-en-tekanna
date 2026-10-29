#!/bin/sh
# SeeTangent's icons from app/icon.svg (ImageMagick): favicon.ico (16, 32, 48), the Apple touch
# icon (180, on the page's background, as iOS does not round transparent icons), 192 and 512 for
# the web manifest, and the share image og.jpg (1200x630): the logo and name beside a render of
# the office example keyboard from its 3D gold (red keys, printed legends).
#   sh keyboard-from-photo/publishing/make-icons.sh
set -e
cd "$(dirname "$0")/../app"
magick -background none -density 600 icon.svg -define icon:auto-resize=48,32,16 favicon.ico
magick -background "#f5efe7" -density 600 icon.svg -resize 160x160 -gravity center -extent 180x180 apple-touch-icon.png
magick -background none -density 600 icon.svg -resize 192x192 icon-192.png
magick -background none -density 600 icon.svg -resize 512x512 icon-512.png
REF=../eval/references/boards/office-black-100/compare.jpg
magick "$REF" -crop 900x403+0+403 +repage -fuzz 6% -trim +repage -resize 600x -background "#f5efe7" -gravity center -extent 640x630 "$TMPDIR/og-board.png"
magick icon-512.png -resize 150x150 "$TMPDIR/og-logo.png"
magick -density 72 -size 1200x630 xc:"#f5efe7" "$TMPDIR/og-logo.png" -gravity northwest -geometry +70+170 -composite \
  -font /System/Library/Fonts/Supplemental/Georgia.ttf -fill "#1f1a17" -pointsize 74 -annotate +70+330 "SeeTangent" \
  -font /System/Library/Fonts/Supplemental/Arial.ttf -fill "#6b6159" -pointsize 30 -annotate +72+410 "Ett foto in, ett 3D-tangentbord ut" \
  "$TMPDIR/og-board.png" -gravity east -geometry +10+0 -composite -quality 86 og.jpg
