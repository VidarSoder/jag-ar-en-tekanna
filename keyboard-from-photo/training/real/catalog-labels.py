"""Make conservative reader labels from catalogue facts."""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(PART / "training" / "reader"))
import vocab  # noqa: E402

CATALOG = PART / "training" / "sources" / "keyboard-catalog-2026-11-01.csv"
# the catalogue's language layouts that are ISO boards (an extra key beside left Shift, a tall Enter)
ISO_TERMS = {"FR", "ISO-DE", "ES", "IT", "AZERTY", "BE", "CH", "CZ", "CZ/SK", "NL", "PT", "DA", "DANSK", "SPANSK", "FRANSKA",
             "ITALIENSK", "SCHWEIZISK", "UK", "DE", "NORDIC", "SE", "SV", "NO", "FI"}


def labels_for(row):
    """Return indexes and a concise provenance string for known catalogue facts."""
    labels, sources = {}, {}
    lists = vocab.VOCAB

    def put(head, value, fact):
        if value in lists[head]:
            labels[head] = lists[head].index(value)
            sources[head] = fact

    form = row.get("form_factor", "").strip().lower()
    size_map = {"full_size": "100", "tkl": "tkl", "75_percent": "75", "65_percent": "65", "60_percent": "60", "40_percent": "40"}
    if form in size_map:
        put("size", size_map[form], f"form_factor={row['form_factor']}")
    if form == "split":
        put("split", "split", f"form_factor={row['form_factor']}")
    elif form and form not in {"alice_70_percent", "numpad_macropad", "96_percent"}:
        put("split", "unibody", f"form_factor={row['form_factor']}")

    layout = row.get("layouts", "").strip()
    terms = [x.strip().upper() for x in re.split(r"[;,]", layout) if x.strip()]
    # every listed layout must say the same standard: Europe's languages (FR, DE, ES ...) are ISO boards, so
    # "ANSI; FR" is either, and an unknown term (JIS, RU, INT ...) leaves the standard unknown
    standards = {"ansi" if term == "ANSI" else "iso" if term.startswith("ISO") or term in ISO_TERMS else None for term in terms}
    if len(standards) == 1 and None not in standards:
        put("standard", standards.pop(), f"layouts={layout}")

    brand, model = row.get("brand", "").strip(), row.get("model", "").strip()
    candidate = vocab.model_name((brand + " " + model).strip())
    if candidate in lists["model"] and candidate != "none":
        put("model", candidate, f"brand={brand}; model={model}")

    switches = row.get("switch_type", "").lower()
    if "scissor" in switches and not any(x in switches for x in ("mechanical", "rubber", "membrane")):
        put("build", "scissor-membrane", f"switch_type={row['switch_type']}")
    profile = row.get("keycap_profile", "").strip().lower()
    profile_map = {"oem": "oem", "oem profile": "oem", "cherry": "cherry", "cherry profile": "cherry",
                   "sa": "sa", "dsa": "dsa", "xda": "xda", "kat": "kat", "mt3": "mt3"}
    if profile in profile_map:
        put("profile", profile_map[profile], f"keycap_profile={row['keycap_profile']}")

    return labels, sources


def catalogue_labels(rows):
    """Label rows, dropping form heads when a named model has catalogue variants."""
    prepared = []
    for row in rows:
        labels, sources = labels_for(row)
        model = labels.get("model")
        prepared.append((row, labels, sources, model))
    forms = {}
    for row, labels, _, model in prepared:
        if model is not None:
            forms.setdefault(model, {"size": set(), "standard": set()})
            for head in ("size", "standard"):
                if head in labels:
                    forms[model][head].add(vocab.VOCAB[head][labels[head]])
    result = []
    for row, labels, sources, model in prepared:
        for head in ("size", "standard"):
            if model is not None and len(forms[model][head]) > 1:
                labels.pop(head, None)
                sources.pop(head, None)
        # Reference-board checks show these family-level catalogue facts do not identify the pictured variant.
        if model is not None and (vocab.VOCAB["model"][model], "size") == ("topre-realforce", "size"):
            labels.pop("size", None)
            sources.pop("size", None)
        if model is not None and vocab.VOCAB["model"][model] == "asus-rog-azoth":
            head = "standard"
            if head in labels:
                labels.pop(head, None)
                sources.pop(head, None)
        result.append({"id": "catalog:" + row["id"], "labels": labels, "from": sources})
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--catalog", type=Path, default=CATALOG)
    args = ap.parse_args()
    with args.catalog.open(newline="", encoding="utf-8") as f, Path(args.out).open("w", encoding="utf-8") as out:
        for record in catalogue_labels(list(csv.DictReader(f))):
            out.write(json.dumps(record, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
