"""A photo crop, enlarged, with a labelled pixel grid: for reading corners and key edges off by
eye. Grid lines every `step` photo pixels (labelled every 5 steps), in photo coordinates.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/references/measuring/zoom.py \
        <photo> <out.jpg> x0 y0 x1 y1 [--step 10] [--zoom 4] [--points x,y x,y ...]
"""

import sys

from PIL import Image, ImageDraw, ImageFont

FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"


def main():
    args = sys.argv[1:]
    opts = {"--step": 10, "--zoom": 4}
    points = []
    if "--points" in args:
        i = args.index("--points")
        points = [tuple(float(v) for v in p.split(",")) for p in args[i + 1:]]
        args = args[:i]
    for k in list(opts):
        if k in args:
            i = args.index(k)
            opts[k] = float(args[i + 1])
            del args[i:i + 2]
    photo, out, x0, y0, x1, y1 = args[0], args[1], *map(int, args[2:6])
    step, zoom = opts["--step"], opts["--zoom"]
    im = Image.open(photo).convert("RGB").crop((x0, y0, x1, y1))
    im = im.resize((round(im.width * zoom), round(im.height * zoom)), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    font = ImageFont.truetype(FONT, 14)
    first = lambda a: int(-(-a // step) * step)
    for gx in range(first(x0), x1 + 1, int(step)):
        major = gx % (step * 5) == 0
        X = (gx - x0) * zoom
        d.line([(X, 0), (X, im.height)], fill=(255, 230, 0) if major else (255, 120, 0), width=1)
        if major:
            d.text((X + 2, 2), str(gx), fill=(255, 230, 0), font=font)
    for gy in range(first(y0), y1 + 1, int(step)):
        major = gy % (step * 5) == 0
        Y = (gy - y0) * zoom
        d.line([(0, Y), (im.width, Y)], fill=(255, 230, 0) if major else (255, 120, 0), width=1)
        if major:
            d.text((2, Y + 2), str(gy), fill=(255, 230, 0), font=font)
    for px, py in points:
        X, Y = (px - x0) * zoom, (py - y0) * zoom
        d.ellipse([X - 5, Y - 5, X + 5, Y + 5], outline=(0, 255, 255), width=2)
    im.save(out, quality=90)


if __name__ == "__main__":
    main()
