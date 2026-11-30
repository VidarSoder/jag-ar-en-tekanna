#!/bin/sh
# SeeTangent's icons from app/icon.svg (ImageMagick): favicon.ico (16, 32, 48), the Apple touch
# icon (180, on the page's background, as iOS does not round transparent icons), 192 and 512 for
# the web manifest, and the share image og.jpg (1200x630) from share-card.html: the name over the
# Swedish office keyboard on its desk.
#   sh keyboard-from-photo/publishing/make-icons.sh
set -e
cd "$(dirname "$0")/../app"
magick -background none -density 600 icon.svg -define icon:auto-resize=48,32,16 favicon.ico
magick -background "#f5efe7" -density 600 icon.svg -resize 160x160 -gravity center -extent 180x180 apple-touch-icon.png
magick -background none -density 600 icon.svg -resize 192x192 icon-192.png
magick -background none -density 600 icon.svg -resize 512x512 icon-512.png
# The share image: the page served from the repository's root, taken at twice the size.
port=4897
python3 -m http.server $port --bind 127.0.0.1 --directory ../.. > /dev/null 2>&1 &
server=$!
trap 'kill $server' EXIT
sleep 1
SCHEME=light node ../../mug-from-photo/publishing/capture.mjs "http://127.0.0.1:$port/keyboard-from-photo/publishing/share-card.html" "$TMPDIR/og.png" 1200 630 2
magick "$TMPDIR/og.png" -resize 1200x630 -strip -sampling-factor 4:2:0 -quality 86 og.jpg
