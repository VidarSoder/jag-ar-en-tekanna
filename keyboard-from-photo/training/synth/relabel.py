"""New labels for photos already drawn, after a change to how describe.py labels a board (not to the
board itself): each row's labels are made again from its seed, drawn as before 2026-11-01
(describe(seed, before=True)), every other label must come out as before (the same board), and only
the layout, standard and size are replaced (describe.py named_labels and vocab.json refForm,
2026-10-31 and 2026-11-01). A row whose other labels differ (a board drawn by an older describe.py)
is kept as it was and counted. The old file is kept beside it as scenes-before-<date>.jsonl.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/synth/relabel.py <scenes.jsonl>
"""

import datetime
import importlib.util
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("describe", HERE / "describe.py")
describe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(describe)
REPLACED = ("ref", "standard", "size")


def main():
    path = Path(sys.argv[1])
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    made, changed, kept = {}, 0, 0
    for row in rows:
        if row["seed"] not in made:
            made[row["seed"]] = describe.describe(row["seed"], before=True)[1]
        new = made[row["seed"]]
        if any(new.get(k) != row["labels"].get(k) for k in row["labels"] if k not in REPLACED):
            kept += 1
            continue
        if any(new[k] != row["labels"].get(k) for k in REPLACED):
            changed += 1
        row["labels"] = {**row["labels"], **{k: new[k] for k in REPLACED}}
    shutil.copy(path, path.with_name(f"scenes-before-{datetime.date.today()}.jsonl"))
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{len(rows)} rows: {changed} relabelled, {kept} kept as they were (another board than describe.py makes now)")


if __name__ == "__main__":
    sys.exit(main())
