"""A copy of a real key set with the legends Claude read off the caps for how the board spells them
(training/real/labelling/claude-reads.py --style), and the numpad keys' wrong nav legends left out.

real-keys-settled's legends are the layout's spelling where k3 agreed (pseudo-labels.py). A pilot read of 302 styled
keys (2026-11-21) found them right where two readers could vouch (198 of 200), with two exceptions this mends:
- a media F-row's main legend is its icon (☀, ⏯, 🔊 ...), which the layout library never spells: the confirmed reads
  set it (their legends replace "shows" and leave "unsure");
- the numpad's keys carry the layout's nav legend (End, PgDn, PgUp, Home, Del, arrows) where the cap's large legend
  is the digit: the rightmost key of each nav legend the board has twice has its legends made unsure.
A second set holds only the boards with a confirmed media-icon legend, to be given its own share (there are few).

    python3 styled-real-keys.py <real key set> <labels.jsonl>[,<labels.jsonl>...] <new set> <media-only set>
"""
import json
import os
import sys

NAV = {"Home", "End", "PgUp", "PgDn", "Ins", "Del", "↑", "↓", "←", "→"}
ICONS = set("☼☀⧉▦◡◠⏪⏯⏩🔇🔉🔊🔈")


def main():
    src, label_files, dst, media_dst = sys.argv[1], sys.argv[2].split(","), sys.argv[3], sys.argv[4]
    labels = {}
    for path in label_files:
        for line in open(path):
            r = json.loads(line)
            if r["status"] == "confirmed":
                labels[(r["board"], r["key"])] = r["keyLabel"]["legend"]
    for d in (dst, media_dst):
        os.makedirs(os.path.join(d, "boards"))
    used = numpad = 0
    media_boards = []
    for name in sorted(os.listdir(os.path.join(src, "boards"))):
        board = json.load(open(os.path.join(src, "boards", name)))
        by_legend = {}
        for k in board["keys"]:
            m = (k.get("legend") or {}).get("main")
            if m in NAV:
                by_legend.setdefault(m, []).append(k)
        pad = {id(max(ks, key=lambda k: k["u"][0])) for ks in by_legend.values() if len(ks) > 1}
        has_icon = False
        for k in board["keys"]:
            got = labels.get((board["id"], k["index"]))
            if got is not None:
                shows = {"main": got.get("main", ""), "shift": got.get("shift", "")}
                if got.get("altgr"):
                    shows["altgr"] = got["altgr"]
                k["shows"] = shows
                k["unsure"] = [u for u in (k.get("unsure") or []) if u not in shows]
                has_icon |= shows["main"] in ICONS
                used += 1
            elif id(k) in pad and k.get("shows"):
                k["unsure"] = sorted(set(k.get("unsure") or []) | set(k["shows"]))
                k["shows"] = {}
                numpad += 1
        text = json.dumps(board, ensure_ascii=False)
        with open(os.path.join(dst, "boards", name), "w") as f:
            f.write(text)
        if has_icon:
            media_boards.append(board["seed"])
            with open(os.path.join(media_dst, "boards", name), "w") as f:
                f.write(text)
    keep = {str(s) for s in media_boards}
    for d, only in ((dst, None), (media_dst, keep)):
        os.symlink(os.path.abspath(os.path.join(src, "photos")), os.path.join(d, "photos"))
        with open(os.path.join(src, "scenes.jsonl")) as a, open(os.path.join(d, "scenes.jsonl"), "w") as b:
            for line in a:
                if only is None or str(json.loads(line).get("seed")) in only:
                    b.write(line)
        with open(os.path.join(d, "README.txt"), "w") as f:
            f.write(f"{os.path.basename(src)} with Claude's style reads (training/keys/styled-real-keys.py): {used} keys "
                    f"take the read legends, {numpad} numpad keys' nav legends unsure"
                    + (f"; only the {len(keep)} boards with a media-icon legend" if only else "") + ".\n")
    print(f"{used} keys take a read legend; {numpad} numpad nav legends unsure; {len(media_boards)} boards with a media icon")


if __name__ == "__main__":
    main()
