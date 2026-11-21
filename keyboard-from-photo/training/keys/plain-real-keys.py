"""A copy of a real key set whose legends teach only what the layout spells the way real caps print it.

real-keys-settled comes from training/real/pseudo-labels.py: a key's legend is "confirmed" where the layout and k3
agreed, and k3 had only ever seen the layout library's spelling. So the real photos taught that spelling exactly
where real boards print otherwise (2026-11-20, on the four-teacher chain's 9,100 printed reference legends): 'F2'
where an Apple-style media row prints ☀ (184 of the set's 720 boards label F2 'F2', none an icon), '⟵' where the cap
prints '←', '⇧ Shift' where it prints '⇧', 'Enter ↵' for '↵', arrows for carets or triangles, '-' for an en dash.

Here every key whose main legend is a word (more than one character: modifiers, F-keys, nav keys) or one of the
signs real boards spell in styles (STYLED) has its legends made unsure, so train-keys.py leaves them out; the key's
place, kind and cap stay. Letters, digits and punctuation keep teaching. The styles themselves come from the
synthetic styled sets (training/synth/spelling_styles.py).

    python3 plain-real-keys.py <real key set> <new set>     (photos are linked, not copied)
"""
import json
import os
import sys

STYLED = set("⟵←↑→↓-–−⇧↵↩⏎⇥↹⇪⌘⌥⌫⌦")


def styled(text):
    return bool(text) and (len(text) > 1 or text in STYLED)


def main():
    src, dst = sys.argv[1], sys.argv[2]
    os.makedirs(os.path.join(dst, "boards"))
    kept = dropped = 0
    for name in sorted(os.listdir(os.path.join(src, "boards"))):
        board = json.load(open(os.path.join(src, "boards", name)))
        for k in board["keys"]:
            shows = k.get("shows")
            if shows is None:
                continue
            if styled(shows.get("main")) or styled(shows.get("shift")):
                unsure = list(k.get("unsure") or ())
                for which in shows:
                    if which not in unsure:
                        unsure.append(which)
                k["shows"], k["unsure"] = {}, unsure
                dropped += 1
            elif shows.get("main"):
                kept += 1
        with open(os.path.join(dst, "boards", name), "w") as f:
            json.dump(board, f, ensure_ascii=False)
    os.symlink(os.path.abspath(os.path.join(src, "photos")), os.path.join(dst, "photos"))
    for name in ("scenes.jsonl",):
        with open(os.path.join(src, name), "rb") as a, open(os.path.join(dst, name), "wb") as b:
            b.write(a.read())
    with open(os.path.join(dst, "README.txt"), "w") as f:
        f.write(f"{os.path.basename(src)} with styled legends left out (training/keys/plain-real-keys.py): "
                f"{kept} keys keep a main legend, {dropped} styled keys have their legends unsure.\n")
    print(f"{kept} keys keep a main legend; {dropped} styled keys made unsure")


if __name__ == "__main__":
    main()
