#!/usr/bin/env bash
# The page's icons and share image, written into app/:
#   icon.svg               the favicon (modern browsers)
#   favicon.ico            16 + 32 px, for browsers and tools that ask for /favicon.ico
#   apple-touch-icon.png   180 px, for the home screen on iOS
#   icon-192.png, icon-512.png   for the web app manifest
#   og.jpg                 1200×630 share image, a real mug rendered by the app (share-card.html)
# Needs ImageMagick, rsvg-convert (librsvg) and Google Chrome.
#
#   bash mug-from-photo/publishing/make-icons.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HERE/../app"

cat > "$APP/icon.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#e5432f"/><path d="M21.3 14.6h1.2a3.3 3.3 0 0 1 0 6.6h-1.9" fill="none" stroke="#ffd447" stroke-width="2.4" stroke-linecap="round"/><path d="M7.3 11.8l1.3 10.6a2.9 2.9 0 0 0 2.9 2.6h6a2.9 2.9 0 0 0 2.9-2.6l1.3-10.6z" fill="#ffd447"/><ellipse cx="14.5" cy="11.8" rx="7.4" ry="3.4" fill="#fffaf0"/><circle cx="16.6" cy="12.1" r="2" fill="#1d1916"/><circle cx="17.3" cy="11.4" r="0.6" fill="#fffaf0"/></svg>
SVG

for size in 16 32 180 192 512; do
  rsvg-convert -w $size -h $size "$APP/icon.svg" -o "$HERE/.icon-$size.png"
done
magick "$HERE/.icon-16.png" "$HERE/.icon-32.png" "$APP/favicon.ico"
# The home-screen icon is square and gets its corners rounded by the system: no transparent corners.
magick -size 180x180 xc:"#e5432f" "$HERE/.icon-180.png" -composite -strip "$APP/apple-touch-icon.png"
for size in 192 512; do magick "$HERE/.icon-$size.png" -strip "$APP/icon-$size.png"; done
rm "$HERE"/.icon-*.png

# The share image: serve the part's folder so the card can use the app's own code.
port=8790
python3 -m http.server $port --bind 127.0.0.1 --directory "$HERE/.." > /dev/null 2>&1 &
server=$!
trap 'kill $server' EXIT
sleep 1
SCHEME=light node "$HERE/capture.mjs" "http://127.0.0.1:$port/publishing/share-card.html" "$HERE/.og.png" 1200 630 1
# JPEG, small enough for every preview (WhatsApp skips images over ~300 kB).
magick "$HERE/.og.png" -strip -sampling-factor 4:2:0 -quality 84 "$APP/og.jpg" && rm "$HERE/.og.png"
ls -l "$APP"/icon.svg "$APP"/favicon.ico "$APP"/apple-touch-icon.png "$APP"/icon-*.png "$APP"/og.jpg
