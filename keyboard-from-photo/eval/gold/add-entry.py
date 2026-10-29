"""Add or change one gold entry, safely while others do the same: takes a lock, reads gold.json
fresh, puts the entry in its set (replacing one with the same id, wherever it was), writes it back.
Every change to gold.json goes through here, so two helpers adding photos at once never lose one
another's entries.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/gold/add-entry.py <keyboards|wide|removed> <entry.json>
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/gold/add-entry.py <set> - < entry.json
"""

import fcntl
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOLD = HERE / "gold.json"


def main():
    target, source = sys.argv[1], sys.argv[2]
    if target not in ("keyboards", "wide", "removed"):
        sys.exit("the set is keyboards, wide or removed")
    entry = json.loads(sys.stdin.read() if source == "-" else Path(source).read_text())
    if not entry.get("id"):
        sys.exit("the entry has no id")
    with open(HERE / ".gold.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        gold = json.loads(GOLD.read_text())
        for name in ("keyboards", "wide", "removed"):
            gold[name] = [e for e in gold.get(name, []) if e.get("id") != entry["id"]]
        gold[target].append(entry)
        tmp = GOLD.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(gold, indent=1, ensure_ascii=False) + "\n")
        tmp.replace(GOLD)
    print(f"{entry['id']} -> {target}; {len(gold['keyboards'])} main, {len(gold['wide'])} wide, {len(gold['removed'])} removed")


if __name__ == "__main__":
    main()
