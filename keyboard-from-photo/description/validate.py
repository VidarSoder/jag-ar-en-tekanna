"""Check keyboard/1: the schema itself, every instance that must pass and every one that must fail.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/description/validate.py

examples/ and corpus/ must validate (schema + the cross-field checks below); invalid/ must be
rejected, each for at least one reason; keycap-profiles.json must match $defs/profileGeometry.
Exit status 1 if anything is off.
"""
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

root = Path(__file__).resolve().parent
schema = json.load(open(root / "keyboard-1.schema.json"))
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema, format_checker=FormatChecker())

IMPLICIT_BODIES = {"main", "left", "right"}


def cross_field_errors(d):
    """What the schema cannot check: counts, references between ids, pointers, patch rules."""
    errs = []
    keys = d.get("keys", [])
    patch = d.get("keysMode") == "patch"

    # Bodies and clusters: unique ids, every reference resolves.
    body_ids = [b["id"] for b in d.get("bodies", [])]
    if len(body_ids) != len(set(body_ids)):
        errs.append("duplicate body id")
    known_bodies = set(body_ids) if body_ids else IMPLICIT_BODIES
    cluster_ids = [c["id"] for c in d.get("clusters", [])]
    if len(cluster_ids) != len(set(cluster_ids)):
        errs.append("duplicate cluster id")
    for b in d.get("bodies", []):
        to = b.get("attachment", {}).get("to")
        if to is not None and to not in known_bodies:
            errs.append(f"body {b['id']} attached to unknown body {to}")
        if to == b["id"]:
            errs.append(f"body {b['id']} attached to itself")
    for c in d.get("clusters", []):
        if "body" in c and c["body"] not in known_bodies:
            errs.append(f"cluster {c['id']} on unknown body {c['body']}")
    form = d.get("form", {})
    if form.get("split") == "split" and body_ids and len(body_ids) < 2:
        errs.append("split board with fewer than two bodies")
    if form.get("split") == "modular" and len(body_ids) < 2:
        errs.append("modular board with fewer than two bodies")

    key_ids = set()
    for i, k in enumerate(keys):
        if "body" in k and k["body"] not in known_bodies:
            errs.append(f"keys/{i} on unknown body {k['body']}")
        if "half" in k and body_ids and k["half"] not in body_ids and "body" not in k:
            errs.append(f"keys/{i} half {k['half']} names no body")
        if "cluster" in k and k["cluster"] not in cluster_ids:
            errs.append(f"keys/{i} in unknown cluster {k['cluster']}")
        if "id" in k:
            if k["id"] in key_ids:
                errs.append(f"keys/{i} duplicate key id {k['id']}")
            key_ids.add(k["id"])
        if patch:
            pose = k.get("pose", {})
            placed = ("x" in k and "y" in k) or ("xMm" in pose and "yMm" in pose)
            if "iso" not in k and "at" not in k and not placed:
                errs.append(f"keys/{i} patch matches nothing and has no position to add")
        else:
            if "at" in k or "remove" in k:
                errs.append(f"keys/{i} uses at/remove outside patch mode")
            pose = k.get("pose", {})
            if not ("x" in k and "y" in k) and not ("xMm" in pose and "yMm" in pose):
                errs.append(f"keys/{i} has no position (x, y or pose xMm, yMm)")
    named = {k["cluster"] for k in keys if "cluster" in k}
    for c in d.get("clusters", []):
        if "match" not in c and c["id"] not in named:
            errs.append(f"cluster {c['id']} has no keys: no key names it and it has no match")
    for kind in ("controls", "screens", "connectors"):
        for i, c in enumerate(d.get("features", {}).get(kind, [])):
            if "body" in c and c["body"] not in known_bodies:
                errs.append(f"features/{kind}/{i} on unknown body {c['body']}")

    # Key count against a complete array.
    if keys and not patch and "keyCount" in form:
        n = sum(1 for k in keys if k.get("kind", "key") in ("key", "multiway", "button", "touch"))
        if n != form["keyCount"]:
            errs.append(f"keyCount {form['keyCount']} != {n} keys")

    # Provenance pointers point somewhere.
    for ptr in d.get("provenance", {}):
        cur = d
        try:
            for part in ptr.split("/")[1:]:
                part = part.replace("~1", "/").replace("~0", "~")
                cur = cur[int(part)] if isinstance(cur, list) else cur[part]
        except (KeyError, IndexError, ValueError, TypeError):
            errs.append(f"provenance pointer {ptr} points nowhere")
    return errs


def problems(path):
    d = json.load(open(path))
    errs = [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message[:160]}" for e in validator.iter_errors(d)]
    if not errs:
        errs = cross_field_errors(d)
    return errs


def run():
    bad = 0
    counts = {}
    for folder in ("examples", "corpus"):
        files = sorted((root / folder).glob("*.json"))
        counts[folder] = len(files)
        for p in files:
            errs = problems(p)
            if errs:
                bad += 1
                print(f"FAIL  {folder}/{p.name}")
                for e in errs:
                    print("     ", e)
    rejected = 0
    invalid = sorted((root / "invalid").glob("*.json"))
    for p in invalid:
        errs = problems(p)
        if errs:
            rejected += 1
            print(f"rejected  invalid/{p.name}: {errs[0]}")
        else:
            bad += 1
            print(f"FAIL  invalid/{p.name} was accepted")

    # The builder's keycap profile table.
    profile_check = Draft202012Validator({"$ref": "#/$defs/profileGeometry", "$defs": schema["$defs"]}, format_checker=FormatChecker())
    table = json.load(open(root / "keycap-profiles.json"))
    names = set(schema["$defs"]["profileName"]["enum"])
    for name, g in table["profiles"].items():
        errs = [e.message for e in profile_check.iter_errors(g)]
        if name not in names:
            errs.append("not a profileName")
        if g["basis"] != "unknown" and not g.get("source"):
            errs.append("numbers without a source")
        if errs:
            bad += 1
            print(f"FAIL  keycap-profiles.json {name}: {errs}")

    print(f"\nvalid: {counts['examples']} examples + {counts['corpus']} corpus checked; "
          f"invalid: {rejected}/{len(invalid)} rejected; profiles: {len(table['profiles'])}; failures: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(run())
