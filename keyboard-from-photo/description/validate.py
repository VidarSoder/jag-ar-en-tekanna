import json, sys
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
root = Path(__file__).resolve().parent
schema = json.load(open(root / "keyboard-1.schema.json"))
Draft202012Validator.check_schema(schema)
v = Draft202012Validator(schema, format_checker=FormatChecker())
bad = 0
for p in sorted((root / "examples").glob("*.json")):
    d = json.load(open(p))
    errs = list(v.iter_errors(d))
    extra = []
    if "keys" in d and "keyCount" in d["form"]:
        n = sum(1 for k in d["keys"] if k.get("kind", "key") == "key")
        if n != d["form"]["keyCount"]:
            extra.append(f"keyCount {d['form']['keyCount']} != {n} keys")
    for ptr in d.get("provenance", {}):
        cur = d
        try:
            for part in ptr.split("/")[1:]:
                cur = cur[int(part)] if isinstance(cur, list) else cur[part]
        except (KeyError, IndexError, ValueError):
            extra.append(f"provenance pointer {ptr} points nowhere")
    status = "ok" if not errs and not extra else "FAIL"
    bad += status != "ok"
    print(f"{status}  {p.name}")
    for e in errs: print("   ", list(e.absolute_path), e.message[:200])
    for e in extra: print("   ", e)
sys.exit(1 if bad else 0)
