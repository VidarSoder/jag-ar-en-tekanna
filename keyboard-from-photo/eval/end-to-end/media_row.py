"""Media function rows (2026-11-25). Apple, Keychron, Logitech and other boards print an icon on each F-key (brightness,
mission control, launchpad, media, volume) above its F-number, and the gold takes the icon as the cap's main legend with
the F-number as an extra print (handoff 2026-11-22: icon over F-number on 281 keys of 23 boards). The layout library
writes F1-F12, and the key reader, trained on labels that spell the F-number, reads "F1" on these caps at 0.8-1.0 (on
the Keychrons) while putting a little probability on the icon. So the icons are written in board-wide, only where the
reader's own probabilities say the row is a media row: at least MIN_KEYS keys, F-keys or keys already given an icon,
where the reader gives some icon ICON_P or more. A layout's icons alone are no evidence: the Apple laptop layout prints
them on raspberry-pi-keyboard-norwegian, whose caps say F1-F12 (counting them cost it 4 legends in the replay).

Replayed on the 117 boards' keyRows (the accents2+views2+frames whole check): the gate fires on 6 public boards and no
private board, every one printing icons, and on none of the boards without (the nearest has no F-key at ICON_P: a
private board and kinesis-advantage-kb500 at 0.05-0.1 on one or two keys). Each F-key takes the icon its reading
gives most, with the conventional Apple row (STANDARD) as a small prior (PRIOR) for keys where the reader saw no icon:
+44 public main legends right (keychron-k2 +11, k3 +12, q6 +12, logitech-mx-keys +6, magic-keyboard-us +3,
apple-keyboard-aluminium-numpad 0), none lost. The gate was set on these boards: its firings on unseen photos are
the check that counts. What it misses: boards whose reader
puts nothing on the icons (keychron-k8, the MacBooks; the reader needs real icon-main examples, k11), and caps with
no icon on a media row (a K8's F5 and F6) take the prior's icon.
"""

import os
import re

MEDIA_ROW = os.environ.get("MEDIA_ROW", "1") == "1"
ICON_P = 0.1        # an F-key "shows an icon" where the reader gives some icon this much
MIN_KEYS = 2        # F-keys showing an icon before the row counts as a media row
PRIOR = 0.1         # added to the conventional icon's probability at its place (STANDARD)

ICONS = ("☼", "☀", "⧉", "▦", "◡", "◠", "⏪", "⏯", "⏩", "🔇", "🔈", "🔉", "🔊", "▭", "◷", "▷", "◁", "⏏")
STANDARD = {1: "☼", 2: "☀", 3: "⧉", 4: "▦", 5: "◡", 6: "◠", 7: "⏪", 8: "⏯", 9: "⏩", 10: "🔇", 11: "🔉", 12: "🔊"}
F_KEY = re.compile(r"F([1-9]|1[0-2])")


def icon_p(style):
    """The most the reader's style probabilities give any one icon."""
    return max((p for k, p in (style or {}).items() if k in ICONS), default=0.0)


def icons(kb, styles):
    """{key index: icon} for kb's F1-F12 keys (main legend "F<n>") on a media row; styles: {key index: the key reader's
    style probabilities ({legend: p})}. Empty where the reader does not say the row has icons (MIN_KEYS at ICON_P)."""
    fkeys = {i: int(F_KEY.fullmatch((k.get("legend") or {}).get("main") or "").group(1))
             for i, k in enumerate(kb["keys"]) if F_KEY.fullmatch((k.get("legend") or {}).get("main") or "")}
    shown = [i for i, k in enumerate(kb["keys"]) if (i in fkeys or (k.get("legend") or {}).get("main") in ICONS)
             and icon_p(styles.get(i)) >= ICON_P]           # read as icons (not a layout's icons the reader did not see)
    if not MEDIA_ROW or len(shown) < MIN_KEYS:
        return {}
    out = {}
    for i, n in fkeys.items():
        style = styles.get(i) or {}
        out[i] = max(ICONS, key=lambda ic: style.get(ic, 0.0) + (PRIOR if STANDARD[n] == ic else 0.0))
    return out


def with_icons(kb, styles, label):
    """kb with its media row's icons written in (icons()): each F-key's icon becomes its main legend, its F-number an
    extra print below it (legend layout fkey: main above, extra below). Returns {key index: icon}."""
    got = icons(kb, styles)
    for i, icon in got.items():
        legend = dict(kb["keys"][i].get("legend") or {})
        legend["extra"] = [legend["main"], *[e for e in legend.get("extra") or [] if e != legend["main"]]][:8]
        legend["main"], legend["layout"] = icon, "fkey"
        kb["keys"][i]["legend"] = legend
        kb.setdefault("provenance", {})[f"/keys/{i}/legend"] = {
            "source": "seen", "by": label, "note": "A media row's icon, from the key reader's probabilities (media_row.py)."}
    return got
