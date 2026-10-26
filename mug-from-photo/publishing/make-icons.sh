#!/usr/bin/env bash
# The page's icons and share image, written into app/:
#   icon.svg               the favicon (modern browsers)
#   favicon.ico            16 + 32 px, for browsers and tools that ask for /favicon.ico
#   apple-touch-icon.png   180 px, for the home screen on iOS
#   icon-192.png, icon-512.png   for the web app manifest
#   og.png                 1200×630 share image, a real mug rendered by the app (share-card.html)
# Needs ImageMagick, rsvg-convert (librsvg) and Google Chrome.
#
#   bash mug-from-photo/publishing/make-icons.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HERE/../app"

cat > "$APP/icon.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#e5432f"/><path d="M9 10h11v9a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5zM20 13h1.5a3 3 0 0 1 0 6H20" fill="none" stroke="#ffd447" stroke-width="2.2" stroke-linejoin="round"/><circle cx="12.7" cy="15.2" r="1.15" fill="#ffd447"/><circle cx="16.3" cy="15.2" r="1.15" fill="#ffd447"/><path d="M12.6 19.3h3.8" stroke="#ffd447" stroke-width="1.6" stroke-linecap="round"/></svg>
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
magick "$HERE/.og.png" -strip -quality 92 "$APP/og.png" && rm "$HERE/.og.png"
ls -l "$APP"/icon.svg "$APP"/favicon.ico "$APP"/apple-touch-icon.png "$APP"/icon-*.png "$APP"/og.png
