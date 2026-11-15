"""The labeller's exam: how well does a model (and an effort) review photos, before it reviews for real? A few photos
that Claude (claude-opus-5-5, by eye) has already reviewed are reviewed again by the model under test, on a copy of
the desk that has no trace of those earlier reviews, and its records are scored against Claude's: the keep or drop,
every confirmed field and colour class, and the mask. With the run's tokens and how much of the plan's usage limits
it took, that says which model gives the most good reviews for the plan's limit.

    PY=~/julhus-run/mlx-venv/bin/python; X=keyboard-from-photo/training/real/labelling/codex-exam.py
    $PY $X prepare --exam ~/Desktop/develop/kb-codex-exam     # a fresh exam folder (run before every exam)
    $PY $X score --exam ~/Desktop/develop/kb-codex-exam --stream <codex stream.jsonl> --name <name>
    $PY $X table                                              # every exam's score side by side

`run-codex-on-pro.sh` runs an exam for each job in real-review/codex-exams/ (`<name>.job`: MODEL=, EFFORT=) before
any real batch, with the brief pro-labeller-exam.md in front of the Codex and labeller briefs. The exam folder is
`CLAUDE.md` and this part cloned from this checkout (APFS clones: no space), with a desk whose reviews.jsonl,
masks-fixed/, masks-auto/ and auto.jsonl leave out every exam photo; the photos, witnesses and caches are clones of
the real desk's. Nothing is written to the real desk but real-review/codex-exams/<name>.score.json.

The score, per photo and in all:
- keep: the same verdict as Claude's (a kept render or a dropped good photo is the worst miss).
- fields (board fields and the five colours' classes): `agree` (both confirmed, the same), `wrong` (both confirmed,
  different: the bar is none), `extra` (confirmed where Claude left it uncertain: often right, sometimes not, so
  counted apart), `missed` (Claude confirmed, the model left it uncertain).
- mask (both kept, both with a mask in masks-fixed/): IoU with Claude's mask, and the edge error in px (the pixels
  the two masks disagree on over the length of Claude's outline: about how far the edge is off, on average).
- cost: tokens (input, cached, output) from Codex's session file, and the plan's 5-hour and weekly limits used
  (percent, from the first to the last `rate_limits` of the run; a window reset in between is noted).
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
PART = HERE.parents[2]
ROOT = PART.parent
DESK = PART / "training" / "data" / "real-review"
EXAMS = DESK / "codex-exams"
REFERENCE = "claude-opus-5-5"
# Six photos Claude reviewed after the colour and profile rules of 2026-11-13, chosen 2026-11-15 to test what
# matters most: three masks Claude had to fix (the auto mask cut two knobs out; it took the cable and the case's front
# with it; it had only one half of a split board), a kept photo with nine confirmed fields, a shop cut-out and a
# duplicate (both to drop).
IDS = ["qmk-readme-keyboards-han-8696cdbd9ce1", "wikimedia-commons-1f0c72600374", "odd-f82e89c541c8",
       "shop-kbdfans-com-0058c54436c7", "prisjakt-213250c7a084", "deskthority-net-389e7c242a04"]
CLONED = ["train", "witness", "originals", "cache", "review-only", "original-masks", "masks-auto-r2"]


def jsonl(path):
    if not Path(path).exists():
        return []
    return [json.loads(line) for line in open(path) if line.strip()]


def latest(path):
    out = {}
    for r in jsonl(path):
        out[r["id"]] = r
    return out


def clone(src, dst):
    """An APFS clone (cp -c): the copy takes no space and writing to it never touches the real desk."""
    subprocess.run(["cp", "-c", "-R", str(src), str(dst)], check=True)


def prepare(exam, ids):
    exam = Path(exam).expanduser()
    if exam.resolve() == ROOT.resolve() or (exam / ".git").exists():
        sys.exit(f"{exam} is a checkout, not an exam folder")
    if exam.exists():
        shutil.rmtree(exam)
    part = exam / PART.name
    part.mkdir(parents=True)
    clone(ROOT / "CLAUDE.md", exam / "CLAUDE.md")
    for item in PART.iterdir():                     # the part without its data folder ...
        if item.name != "training":
            clone(item, part / item.name)
    (part / "training").mkdir()
    for item in (PART / "training").iterdir():
        if item.name != "data":
            clone(item, part / "training" / item.name)
    data = part / "training" / "data"
    data.mkdir()
    for item in (PART / "training" / "data").iterdir():   # ... then the data folder without the real desk
        if item.name == "real-review":
            continue
        if item.is_symlink():
            (data / item.name).symlink_to(item.readlink())
        else:
            clone(item, data / item.name)
    desk = data / "real-review"
    desk.mkdir()
    for name in CLONED:
        if (DESK / name).exists():
            clone(DESK / name, desk / name)
    skip = set(ids)
    with open(desk / "reviews.jsonl", "w") as f:
        for r in jsonl(DESK / "reviews.jsonl"):
            if r["id"] not in skip:
                f.write(json.dumps(r) + "\n")
    with open(desk / "auto.jsonl", "w") as f:
        for r in jsonl(DESK / "auto.jsonl"):
            if r.get("id") not in skip:
                f.write(json.dumps(r) + "\n")
    for name in ("masks-fixed", "masks-auto"):
        (desk / name).mkdir()
        for p in (DESK / name).iterdir():
            if p.name.split(".")[0] not in skip:
                clone(p, desk / name / p.name)
    (desk / "sheets").mkdir()
    (desk / "progress.log").write_text("")
    (desk / "exam-ids.txt").write_text(" ".join(ids) + "\n")
    print(f"exam folder {exam}: {len(ids)} photos without their reviews, masks or auto masks")


def binary(path):
    return np.asarray(Image.open(path).convert("L")) > 127


def edge_error(mine, ref):
    """Pixels the masks disagree on over the length of the reference outline: about the mean distance, in px."""
    inner = ref[1:-1, 1:-1] & ref[:-2, 1:-1] & ref[2:, 1:-1] & ref[1:-1, :-2] & ref[1:-1, 2:]
    outline = ref[1:-1, 1:-1].sum() - inner.sum()
    return float((mine ^ ref).sum() / max(outline, 1))


def compare(mine, ref):
    """One photo's exam record against Claude's."""
    out = {"keep": {"mine": mine["usable"]["verdict"], "ref": ref["usable"]["verdict"]}}
    out["keep"]["same"] = out["keep"]["mine"] == out["keep"]["ref"]
    counts = {"agree": [], "wrong": [], "extra": [], "missed": []}
    if mine["usable"]["verdict"] != "drop" and ref["usable"]["verdict"] != "drop":
        for group, key in (("fields", "value"), ("colours", "class")):
            a, b = mine.get(group) or {}, ref.get(group) or {}
            for name in sorted(set(a) | set(b)):
                x, y = a.get(name) or {}, b.get(name) or {}
                cx, cy = x.get("status") == "confirmed", y.get("status") == "confirmed"
                vx = x.get(key) if group == "fields" or x.get("value") is not None else None
                vy = y.get(key) if group == "fields" or y.get("value") is not None else None
                tag = f"{group[0]}:{name}"
                if cx and cy:
                    counts["agree" if vx == vy else "wrong"].append(tag if vx == vy else f"{tag} {vx!r} vs {vy!r}")
                elif cx:
                    counts["extra"].append(f"{tag} {vx!r}")
                elif cy:
                    counts["missed"].append(f"{tag} {vy!r}")
    out["fields"] = counts
    out["mask"] = {"mine": (mine.get("mask") or {}).get("verdict"), "ref": (ref.get("mask") or {}).get("verdict")}
    return out


def cost(stream, codex_home=Path.home() / ".codex"):
    thread = None
    for line in Path(stream).read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "thread.started":
            thread = e.get("thread_id")
    files = sorted((codex_home / "sessions").glob(f"*/*/*/rollout-*-{thread}.jsonl")) if thread else []
    if len(files) != 1:
        return {"error": f"{len(files)} session files for thread {thread}"}
    tokens = {"responses": 0, "input": 0, "cached": 0, "output": 0, "reasoning": 0}
    limits, model = [], None
    for line in files[0].read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        p = e.get("payload") or {}
        if e.get("type") == "turn_context":
            model = p.get("model") or model
        elif e.get("type") == "token_usage_record" and p.get("usage"):
            u = p["usage"]
            tokens["responses"] += 1
            tokens["input"] += int(u.get("input_tokens") or 0)
            tokens["cached"] += int(u.get("cached_input_tokens") or 0)
            tokens["output"] += int(u.get("output_tokens") or 0)
            tokens["reasoning"] += int(u.get("reasoning_output_tokens") or 0)
        elif isinstance(p, dict) and p.get("type") == "token_count" and (p.get("rate_limits") or {}).get("primary"):
            limits.append(p["rate_limits"])
    used = {}
    if limits:
        for w in ("primary", "secondary"):
            a, b = limits[0].get(w) or {}, limits[-1].get(w) or {}
            used[w] = {"from": a.get("used_percent"), "to": b.get("used_percent"),
                       "window_minutes": b.get("window_minutes"),
                       "reset_between": a.get("resets_at") != b.get("resets_at")}
    return {"model": model, "thread": thread, "tokens": tokens, "limits": used}


def score(exam, stream, name):
    exam = Path(exam).expanduser()
    desk = exam / PART.name / "training" / "data" / "real-review"
    ids = (desk / "exam-ids.txt").read_text().split()
    mine, ref = latest(desk / "reviews.jsonl"), latest(DESK / "reviews.jsonl")
    photos, total = {}, {"photos": len(ids), "reviewed": 0, "keep_same": 0, "agree": 0, "wrong": 0, "extra": 0,
                         "missed": 0, "masks": 0, "iou": [], "edge_px": []}
    for pid in ids:
        r = ref.get(pid)
        if not r or not r["reviewer"].startswith(REFERENCE):
            photos[pid] = {"error": "no reference review by " + REFERENCE}
            continue
        m = mine.get(pid)
        if not m:
            photos[pid] = {"reviewed": False}
            continue
        c = compare(m, r)
        total["reviewed"] += 1
        total["keep_same"] += c["keep"]["same"]
        for k in ("agree", "wrong", "extra", "missed"):
            total[k] += len(c["fields"][k])
        a, b = desk / "masks-fixed" / f"{pid}.png", DESK / "masks-fixed" / f"{pid}.png"
        if c["keep"]["mine"] != "drop" and c["keep"]["ref"] != "drop" and a.exists() and b.exists():
            x, y = binary(a), binary(b)
            if x.shape == y.shape:
                c["mask"]["iou"] = round(float((x & y).sum() / max((x | y).sum(), 1)), 4)
                c["mask"]["edge_px"] = round(edge_error(x, y), 2)
                total["masks"] += 1
                total["iou"].append(c["mask"]["iou"])
                total["edge_px"].append(c["mask"]["edge_px"])
            else:
                c["mask"]["error"] = f"size {x.shape} vs {y.shape}"
        photos[pid] = c
    total["iou"] = round(float(np.mean(total["iou"])), 4) if total["iou"] else None
    total["edge_px"] = round(float(np.mean(total["edge_px"])), 2) if total["edge_px"] else None
    out = {"name": name, "total": total, "cost": cost(stream), "photos": photos}
    EXAMS.mkdir(parents=True, exist_ok=True)
    kept = EXAMS / name          # the exam's own records and masks, kept: the next exam's prepare wipes the folder
    kept.mkdir(exist_ok=True)
    with open(kept / "reviews.jsonl", "w") as f:
        for r in jsonl(desk / "reviews.jsonl"):
            if r["id"] in ids:
                f.write(json.dumps(r) + "\n")
    for pid in ids:
        for p in (desk / "masks-fixed").glob(f"{pid}.*"):
            shutil.copy2(p, kept / p.name)
    if (desk / "progress.log").exists():
        shutil.copy2(desk / "progress.log", kept / "progress.log")
    (EXAMS / f"{name}.score.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"name": name, "total": total, "cost": out["cost"]}, indent=1))


def table():
    rows = [json.loads(p.read_text()) for p in sorted(EXAMS.glob("*.score.json"))]
    print(f"{'exam':28} {'done':>5} {'keep':>5} {'agree':>5} {'wrong':>5} {'extra':>5} {'miss':>5} {'IoU':>7} "
          f"{'edge':>5} {'5h %':>6} {'week %':>7} {'Mtok':>6}")
    for r in rows:
        t, c = r["total"], r["cost"]
        lim = c.get("limits") or {}
        d = {w: (lim[w]["to"] - lim[w]["from"]) if w in lim and lim[w]["to"] is not None and lim[w]["from"] is not None
             else None for w in ("primary", "secondary")}
        tok = c.get("tokens") or {}
        print(f"{r['name']:28} {t['reviewed']:>2}/{t['photos']:<2} {t['keep_same']:>5} {t['agree']:>5} {t['wrong']:>5} "
              f"{t['extra']:>5} {t['missed']:>5} {t['iou'] if t['iou'] is not None else '-':>7} "
              f"{t['edge_px'] if t['edge_px'] is not None else '-':>5} {d['primary'] if d['primary'] is not None else '-':>6} "
              f"{d['secondary'] if d['secondary'] is not None else '-':>7} "
              f"{(tok.get('input', 0) + tok.get('output', 0)) / 1e6:>6.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--exam", required=True)
    p.add_argument("--ids", nargs="*", default=IDS)
    s = sub.add_parser("score")
    s.add_argument("--exam", required=True)
    s.add_argument("--stream", required=True)
    s.add_argument("--name", required=True)
    sub.add_parser("table")
    a = ap.parse_args()
    if a.cmd == "prepare":
        prepare(a.exam, a.ids)
    elif a.cmd == "score":
        score(a.exam, a.stream, a.name)
    else:
        table()


if __name__ == "__main__":
    main()
