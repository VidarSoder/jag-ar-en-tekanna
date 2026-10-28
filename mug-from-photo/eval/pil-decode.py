"""The few ImageMagick calls the harnesses make, done with Pillow instead, for a machine that has
no ImageMagick (the MacBook Pro, where Homebrew cannot build): used only when DECODE_WITH=pil is
set (browser-decode.mjs). The bilinear sampling is the same point sampling at pixel centres as
ImageMagick's -interpolative-resize, but the JPEG decoders differ by a level or so: fine for
checks such as training/labeling/shape-check.mjs, not for recorded scores.

    python3 pil-decode.py size <photo>          -> "<width> <height>" (upright)
    python3 pil-decode.py rgba <photo> <w> <h>   -> raw RGBA, upright, sampled to w x h
    python3 pil-decode.py gray <image> <w> <h>   -> raw 8-bit grey, sampled to w x h
"""

import sys

from PIL import Image, ImageOps


def sampled(im, w, h):
    if im.size == (w, h):
        return im
    # Output pixel centres mapped onto the input's (PIL's affine transform works at centres).
    return im.transform((w, h), Image.AFFINE, (im.width / w, 0, 0, 0, im.height / h, 0), resample=Image.BILINEAR)


def main():
    what, path = sys.argv[1], sys.argv[2]
    im = ImageOps.exif_transpose(Image.open(path))
    if what == "size":
        sys.stdout.write(f"{im.width} {im.height}")
        return
    w, h = int(sys.argv[3]), int(sys.argv[4])
    out = sampled(im.convert("RGBA" if what == "rgba" else "L"), w, h)
    sys.stdout.buffer.write(out.tobytes())


if __name__ == "__main__":
    main()
