"""Icons where real boards print them, and retro pictures on custom caps, for the key finder's boards from
FIRST_SEED (the owner, 2026-11-02: "good things for icons aswell, like old windows icons"). On a share of boards:

- the Windows keys show the Windows logo (or Apple's command sign), the Menu key a list (and now and then a
  pointer);
- the F-row is a laptop's: each F key its number small above and an icon below (brightness, backlight, volume,
  mic, airplane, display, lock, wifi, Bluetooth, print screen, the window grids, media, sleep);
- a few caps carry a multimedia keyboard's or an old desktop's picture (mail, calculator, home, search, My
  Computer, hourglass, floppy, folder, recycle bin, Internet Explorer), or a short text in the pixel face.

Every icon is a glyph of the fonts the builder already has (data/fonts/icons.json): the wavy four-colour Windows
flag and drawn pictures are not in any free font and the builder draws no paths, so they are not here (yet).

Its own random stream, and only from FIRST_SEED (set G's second part, beyond the seeds set G's first part drew on
the Pro): every board drawn before redraws as it was. A key another patch changed is left alone.
"""

import random

from personalise import blank

FIRST_SEED = 606000
SHARE = 0.55
FROW = [["circle-half-stroke", "sun", "lightbulb", "keyboard", "table-cells-large", "magnifying-glass", "backward-step", "play",
         "forward-step", "volume-xmark", "volume-low", "volume-high"],
        ["volume-xmark", "volume-low", "volume-high", "microphone-slash", "circle-half-stroke", "sun", "display", "plane",
         "lock", "wifi", "bluetooth-b-logo", "print"],
        ["moon", "wifi", "display", "circle-half-stroke", "sun", "lightbulb", "volume-xmark", "volume-low", "volume-high",
         "backward-step", "play", "forward-step"],
        ["volume-off", "volume-low", "volume-high", "microphone-slash", "camera", "lock", "plane", "display", "keyboard",
         "moon", "power-off", "print"]]
MEDIA = ["envelope", "calculator", "house", "magnifying-glass", "arrow-left", "arrow-right", "star", "computer", "moon",
         "power-off", "sun", "stop", "eject", "play", "pause", "globe", "eject-sign", "play-pause-sign", "previous-sign",
         "next-sign", "stop-sign", "volume-high", "volume-xmark"]
RETRO = ["hourglass", "hourglass-half", "floppy-disk", "folder", "folder-open", "trash", "trash-can", "desktop", "computer",
         "tv", "internet-explorer-logo", "file-lines", "paintbrush", "palette", "arrow-pointer", "windows-logo", "print",
         "calculator", "envelope", "keyboard", "globe", "gear"]
PIXEL_TEXT = ["e", "C:\\", ">_", "OK", "ESC", "A:", "DIR", "RUN", "1UP", "WIN", "DOS", "BIOS", "F1"]
FKEYS = [f"K{n:02d}" for n in range(1, 13)]


def printed_icons(seed, keys, taken):
    """The board's printed icons: patch entries for keys (applied after every other patch). keys: the expanded
    keys; taken: the ISO positions and ids other patches already changed."""
    if seed < FIRST_SEED:
        return []
    rand = random.Random(f"printed icons {seed}")
    if rand.random() >= SHARE:
        return []
    free = {k.get("iso") or k.get("id"): k for k in keys if (k.get("iso") or k.get("id")) and (k.get("iso") or k.get("id")) not in taken
            and not k.get("r") and k.get("kind", "key") == "key" and k.get("state", "complete") == "complete"}
    out = []

    def at(k):
        return {"iso": k["iso"]} if k.get("iso") else {"id": k["id"]}

    mac = rand.random() < 0.15
    for name in ("lgui", "rgui"):                              # the Windows keys
        k = free.pop(name, None)
        if k and rand.random() < 0.8:
            if mac:
                out.append({**at(k), "legend": {**blank(k.get("legend")), "glyphs": [{"icon": "command", "size": "normal"}]}})
            elif rand.random() < 0.3:                          # small logo beside a word
                out.append({**at(k), "legend": {**blank(k.get("legend")), "glyphs": [
                    {"icon": "windows-logo", "pos": "top-left", "size": "small"}, {"text": "Win", "pos": "bottom-left", "size": "small"}]}})
            else:
                out.append({**at(k), "legend": {**blank(k.get("legend")), "glyphs": [{"icon": "windows-logo", "size": rand.choice(["normal", "large"])}]}})
    k = free.pop("menu", None)
    if k and rand.random() < 0.8:                              # the Menu key: a list, now and then a pointer over it
        glyphs = [{"icon": rand.choice(["rectangle-list", "bars", "list", "file-lines"]), "size": "normal"}]
        if rand.random() < 0.3:
            glyphs.append({"icon": "arrow-pointer", "pos": "top-right", "size": "small"})
        out.append({**at(k), "legend": {**blank(k.get("legend")), "glyphs": glyphs}})
    fkeys = [free.pop(n) for n in FKEYS if n in free]
    if len(fkeys) >= 6 and rand.random() < 0.6:                # a laptop's F-row
        row = rand.choice(FROW)
        for n, k in enumerate(fkeys):
            out.append({**at(k), "legend": {"layout": "fkey", "glyphs": [{"icon": row[n % len(row)], "pos": "bottom-center", "size": "small"}]}})
    if rand.random() < 0.6:                                    # multimedia keys and old desktops' pictures on a few caps
        pool = list(free.values())
        rand.shuffle(pool)
        for k in pool[:rand.randint(2, 10)]:
            if rand.random() < 0.15:
                g = {"text": rand.choice(PIXEL_TEXT), "font": "pixel", "size": rand.choice(["small", "normal"])}
            else:
                g = {"icon": rand.choice(MEDIA if rand.random() < 0.5 else RETRO), "size": rand.choice(["normal", "large"])}
            out.append({**at(k), "legend": {**blank(k.get("legend")), "glyphs": [g]}, "capSwap": {"kind": "other-set"}})
    return out
