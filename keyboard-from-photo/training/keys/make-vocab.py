"""vocab.json for the key reader, from the builder's boards of a pass-2 set (boards/<seed>.json, written by
describe.py --variety keys): every legend seen at least MIN times on main, shift or AltGr (and "<custom>", a cap with its own print), the states,
kinds and marks. An existing vocab.json keeps its lists in order and only gains new values at the end.

    python3 keyboard-from-photo/training/keys/make-vocab.py <set folder> [<set folder> ...]
"""

import collections
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIN = 20
LEGENDS = ("main", "shift", "altgr")                         # as keycrops.py
CUSTOM = "<custom>"                                          # keycrops.CUSTOM


def main():
    seen = {"legend": collections.Counter(), "state": collections.Counter(), "kind": collections.Counter(), "marks": collections.Counter()}
    for folder in map(Path, sys.argv[1:]):
        for path in sorted((folder / "boards").glob("*.json")):
            for key in json.loads(path.read_text())["keys"]:
                seen["legend"].update((key["legend"] or {}).get(k) or "" for k in LEGENDS)
                if key.get("stickers") or (key.get("custom") and not (key["legend"] or {}).get("main")):   # its own print (keycrops.CUSTOM)
                    seen["legend"][CUSTOM] += 1
                seen["state"][key["state"]] += 1
                seen["kind"][key["kind"]] += 1
                seen["marks"].update(key["marks"])
    file = HERE / "vocab.json"
    vocab = json.loads(file.read_text()) if file.exists() else {"legend": ["", "?"], "state": [], "kind": [], "marks": []}
    for name, counts in seen.items():
        keep = [v for v, n in counts.most_common() if n >= (MIN if name == "legend" else 1)]
        vocab[name] += [v for v in keep if v not in vocab[name]]
    file.write_text(json.dumps(vocab, ensure_ascii=False, indent=1) + "\n")
    print(", ".join(f"{k} {len(v)}" for k, v in vocab.items()))


if __name__ == "__main__":
    sys.exit(main())
