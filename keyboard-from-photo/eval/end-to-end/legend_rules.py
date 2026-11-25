"""When the key reader's main legend replaces the layout's (2026-11-17). Replayed on t11+a1+k7's keyRows before it was
written (session scratchpad legend-rules.py; boards split in two halves by id hash), on the library placing's 6,374
main legends: 5,461 -> 5,539 right (+45 and +33 on the two halves), and the reader's fixes of a wrong layout legend
(moved caps, a person's own set) 278 -> 327, so none of those were lost. The rules come from keyboard conventions,
not from the reference boards:

- the same key, another style: a reading that names the same key as the layout's legend (⇧ for "⇧ Shift", "option"
  or ⌥ for Alt, ⟵ for Backspace, ▲ for ↑) is taken from ROLE_SURE on, since the cap's own style is what the photo
  shows and the layout only knows the key (ISO boards print ⇧ ↵ ⟵ alone, Apple prints "option" and "command");
- characters that look alike (O and 0, I 1 | l /, B and 8, S and 5, Z and 2): the layout's stays unless the reader
  is all but certain (CONFUSE_SURE), since the key's place says which one it is far more often than a moved cap does;
- the numpad's second prints (End, PgUp, arrows, Del ...) never replace its digit or point: the cap shows both, the digit is its
  main legend.
"""
from matching import word

SURE = 0.9            # chain.SURE: any reading this sure goes in
ROLE_SURE = 0.2       # the same key in another style
CONFUSE_SURE = 0.995  # a look-alike character over the layout's

ROLES = {
    "shift": ["⇧", "⇧ Shift", "Shift"],
    "enter": ["↵", "⏎", "⌤", "Enter ↵", "Enter", "Return", "⏎ Enter"],
    "backspace": ["⟵", "⌫", "Backspace", "← Backspace", "Delete ⌫"],
    "tab": ["⇥", "↹", "Tab", "Tab ↹"],
    "caps": ["⇪", "Caps Lock", "Caps", "⇪ Caps Lock"],
    "alt": ["Alt", "⌥", "Option", "Alt Option", "⌥ Option", "Opt"],
    "cmd": ["⌘", "Command", "Cmd", "⌘ Command", "⌘ Cmd"],
    "ctrl": ["Ctrl", "Control", "⌃", "Strg"],
    "win": ["⊞", "Win", "❖"],
    "fn": ["Fn", "🌐", "Fn 🌐"],
    "esc": ["Esc", "⎋"],
    "left": ["←", "◀", "‹", "˂", "◄"],
    "right": ["→", "▶", "›", "˃", "►"],
    "up": ["↑", "▲", "˄"],
    "down": ["↓", "▼", "˅", "⌄"],
}
_ROLE = {}
for _role, _names in ROLES.items():
    for _n in _names:
        _ROLE[_n] = _role
        _ROLE[word(_n)] = _role
LOOK_ALIKE = [set("O0"), set("I1|l/"), set("B8"), set("S5"), set("Z2")]
NUMPAD_SECOND = {"End", "Home", "PgUp", "PgDn", "Pg Up", "Pg Dn", "Ins", "Insert", "Del", "Delete", "←", "→", "↑", "↓"}
NUMPAD_POINT = {".", ","}   # the numpad's point prints Del below it as the digits print End, PgUp ...: on the 117 boards'
                            # keyRows (2026-11-25) a second print read over a "." or "," replaced a right legend 8 times
                            # (Del 7, End 1) and a wrong one 3 times; never the right one


def role(text):
    """The key a legend names, however it is printed (None: not one of ROLES)."""
    if not text:
        return None
    return _ROLE.get(text) or _ROLE.get(word(text))


def look_alike(read, have):
    return bool(have) and len(have) == 1 and len(read or "") == 1 and any({have, read} <= s for s in LOOK_ALIKE)


def numpad_second(read, have):
    return bool(have) and (have.isdigit() or have in NUMPAD_POINT) and read in NUMPAD_SECOND


def keep_layout(read, have):
    """The guards alone: the layout's legend stays against a look-alike character or a numpad second print."""
    return look_alike(read, have) or numpad_second(read, have)


def take_main(read, p, have):
    """Whether the reader's main legend `read` (sure p) replaces the layout's `have` ('' where it has none)."""
    if not read or read in ("?", "<custom>") or read == have:
        return False
    if numpad_second(read, have):
        return False
    if look_alike(read, have):
        return p >= CONFUSE_SURE
    if p >= SURE:
        return True
    return p >= ROLE_SURE and role(read) is not None and role(read) == role(have)
