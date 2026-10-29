"""Check keyboard/1: the schema itself, every instance that must pass and every one that must fail.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/description/validate.py

examples/, corpus/ and standard/ must validate (schema + the cross-field checks below); invalid/ must be
rejected, each for at least one reason; keycap-profiles.json must match $defs/profileGeometry;
mechanisms.json must match mechanisms.schema.json, every number in it must carry a basis and a listed
source, and every reference in it must resolve. Every valid instance is also run through the
defaults chain (resolve_internals) to show the builder always gets a complete build, with or
without `internals`. Exit status 1 if anything is off.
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

mech_schema = json.load(open(root / "mechanisms.schema.json"))
Draft202012Validator.check_schema(mech_schema)
mech_validator = Draft202012Validator(mech_schema, format_checker=FormatChecker())
number_validator = Draft202012Validator({"$ref": "#/$defs/number", "$defs": mech_schema["$defs"]})
MECH = json.load(open(root / "mechanisms.json"))
MECHANISMS = MECH["mechanisms"]
BUILDS = MECH["defaults"]["builds"]
SOCKETS = MECH["sockets"]
STAB_TYPES = MECH["stabilizers"]["types"]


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
            named = (k.get("legend") or {}).get("main")              # on a product layout: by what the cap says
            if "iso" not in k and "id" not in k and "at" not in k and not named and not placed:   # matched by position, id, legend or place
                errs.append(f"keys/{i} patch matches nothing and has no position to add")
        elif not (("x" in k and "y" in k) or "pose" in k):
            errs.append(f"keys/{i} has no place (x, y or pose) in a complete key array")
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

    # Internals: references into mechanisms.json, bodies, stabilized keys.
    internals = d.get("internals", {})
    switches = [("switches", d.get("switches", {}))] + [(f"keys/{i}/switch", k["switch"]) for i, k in enumerate(keys) if "switch" in k]
    for where, ref in [("internals", internals.get("mechanism"))] + [(w, sw.get("mechanism")) for w, sw in switches]:
        if ref is not None and ref != "unknown" and ref not in MECHANISMS:
            errs.append(f"{where}: mechanism {ref} is not in mechanisms.json")
    socket = internals.get("pcb", {}).get("socket")
    if socket is not None and socket not in SOCKETS:
        errs.append(f"internals/pcb: socket {socket} is not in mechanisms.json")
    build = internals.get("resolution", {}).get("build")
    if build is not None and build not in BUILDS:
        errs.append(f"internals/resolution: build {build} is not in mechanisms.json")
    stab = internals.get("stabilizers", {})
    if stab.get("type") not in (None, "none", "unknown") and stab["type"] not in STAB_TYPES:
        errs.append(f"internals/stabilizers: type {stab['type']} is not in mechanisms.json")
    for i, layer in enumerate(internals.get("stack", [])):
        if "body" in layer and layer["body"] not in known_bodies:
            errs.append(f"internals/stack/{i} in unknown body {layer['body']}")
    if keys and not patch and stab.get("keys"):
        names = {k.get("iso") for k in keys} | {k.get("id") for k in keys}
        for name in stab["keys"]:
            if name not in names:
                errs.append(f"internals/stabilizers: key {name} is not in keys[]")

    # Key count against a complete array (empty positions are not keys).
    if keys and not patch and "keyCount" in form:
        n = sum(1 for k in keys if k.get("kind", "key") in ("key", "multiway", "button", "touch") and k.get("state") != "empty")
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


FAMILY_MECHANISM = {}
for _id, _m in MECHANISMS.items():
    FAMILY_MECHANISM.setdefault(_m["family"], _id)


def build_of(name):
    """A build with its layers, following sameAs."""
    seen = set()
    while "sameAs" in BUILDS[name]:
        seen.add(name)
        name = BUILDS[name]["sameAs"]
        if name in seen:
            raise ValueError("sameAs loop")
    return name, BUILDS[name]


def resolve_internals(d):
    """The builder's defaults chain, as far as the data says it (mechanisms.json defaults.chain):
    the description's own mechanism, else its switch family, else the form rules, else global.
    The catalogue and cue steps need the catalogue and a reader; here they are the description's
    values. Returns (step, mechanism or None, build name). Never fails."""
    mech = d.get("internals", {}).get("mechanism")
    if mech and mech != "unknown":
        return "description", mech, build_of(MECHANISMS[mech]["fallbackBuild"])[0]
    family = d.get("switches", {}).get("family")
    if family in FAMILY_MECHANISM:
        m = FAMILY_MECHANISM[family]
        return "description", m, build_of(MECHANISMS[m]["fallbackBuild"])[0]
    form = d.get("form", {})
    facts = {"integration": form.get("integration", "standalone"), "height": form.get("height"), "switchesFamily": family}
    for step in MECH["defaults"]["chain"]:
        if step["step"] == "form":
            for rule in step["rules"]:
                if all(facts.get(k) == v for k, v in rule["when"].items()):
                    return "form", None, build_of(rule["build"])[0]
    return "global", None, build_of("global")[0]


def mechanisms_problems():
    """mechanisms.json: its schema, every number's basis and source, every reference."""
    errs = [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message[:160]}" for e in mech_validator.iter_errors(MECH)]
    sources = MECH["sources"]
    counts = {}

    def walk(x, path):
        if isinstance(x, dict):
            if "basis" in x and "value" in x:
                for e in number_validator.iter_errors(x):
                    errs.append(f"{path}: {e.message[:160]}")
                counts[x["basis"]] = counts.get(x["basis"], 0) + 1
            if "source" in x and isinstance(x["source"], str) and x["source"] not in sources:
                errs.append(f"{path}: source {x['source']} not in sources")
            for k, v in x.items():
                if k != "sources":
                    walk(v, f"{path}/{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}/{i}")

    walk(MECH, "")
    for mid, m in MECHANISMS.items():
        if m["fallbackBuild"] not in BUILDS:
            errs.append(f"{mid}: fallbackBuild {m['fallbackBuild']} not in defaults.builds")
        if m.get("variantOf") and m["variantOf"] not in MECHANISMS:
            errs.append(f"{mid}: variantOf {m['variantOf']} unknown")
        # Every mechanism can draw a key with its cap off, itself or through what it inherits.
        cur, hops = mid, 0
        while hops < 8:
            c = MECHANISMS[cur]
            if "capOff" in c and "sameAs" not in c["capOff"]:
                break
            nxt = c["capOff"]["sameAs"] if "capOff" in c else c.get("variantOf")
            if nxt not in MECHANISMS:
                errs.append(f"{mid}: capOff does not resolve")
                break
            cur, hops = nxt, hops + 1
        else:
            errs.append(f"{mid}: capOff loop")
    for bid, b in BUILDS.items():
        if "sameAs" in b and b["sameAs"] not in BUILDS:
            errs.append(f"build {bid}: sameAs unknown")
        if "mechanism" in b and b["mechanism"] not in MECHANISMS:
            errs.append(f"build {bid}: mechanism unknown")
        if "sameAs" not in b and not b.get("layers"):
            errs.append(f"build {bid}: no layers")
    for step in MECH["defaults"]["chain"]:
        if "build" in step and step["build"] not in BUILDS:
            errs.append(f"chain {step['step']}: build unknown")
        for rule in step.get("rules", []):
            if "build" in rule and rule["build"] not in BUILDS:
                errs.append(f"chain {step['step']}: build {rule['build']} unknown")
            if "mechanism" in rule and rule["mechanism"] not in MECHANISMS:
                errs.append(f"chain {step['step']}: mechanism {rule['mechanism']} unknown")
    for t in STAB_TYPES:
        if t not in schema["$defs"]["internals"]["properties"]["stabilizers"]["properties"]["type"]["enum"]:
            errs.append(f"stabilizer type {t} not in the schema's enum")
    for sock in SOCKETS:
        if not sock.replace("-", "").isalnum():
            errs.append(f"socket id {sock}")
    mech_layers = set(mech_schema["$defs"]["layerKind"]["enum"])
    if mech_layers != set(schema["$defs"]["layerKind"]["enum"]):
        errs.append("layerKind differs between the two schemas")
    return errs, counts


def problems(path):
    d = json.load(open(path))
    errs = [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message[:160]}" for e in validator.iter_errors(d)]
    if not errs:
        errs = cross_field_errors(d)
    return errs


def run():
    bad = 0
    counts = {}
    resolved = {}
    with_internals = 0
    for folder in ("examples", "corpus", "standard"):
        files = sorted((root / folder).glob("*.json"))
        counts[folder] = len(files)
        for p in files:
            errs = problems(p)
            if errs:
                bad += 1
                print(f"FAIL  {folder}/{p.name}")
                for e in errs:
                    print("     ", e)
                continue
            d = json.load(open(p))
            with_internals += "internals" in d
            try:
                step, _, build = resolve_internals(d)
            except Exception as e:  # the builder must never fail
                bad += 1
                print(f"FAIL  {folder}/{p.name}: defaults chain failed: {e}")
                continue
            resolved[(step, build)] = resolved.get((step, build), 0) + 1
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

    # The builder's mechanism table.
    merrs, basis_counts = mechanisms_problems()
    for e in merrs:
        bad += 1
        print(f"FAIL  mechanisms.json {e}")

    print("\ndefaults chain (step -> build: instances): " + ", ".join(f"{s} -> {b}: {n}" for (s, b), n in sorted(resolved.items())))
    print(f"valid: {counts['examples']} examples + {counts['corpus']} corpus + {counts['standard']} standard checked ({with_internals} with internals); "
          f"invalid: {rejected}/{len(invalid)} rejected; profiles: {len(table['profiles'])}; "
          f"mechanisms: {len(MECHANISMS)}, numbers by basis {dict(sorted(basis_counts.items()))}; failures: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(run())
