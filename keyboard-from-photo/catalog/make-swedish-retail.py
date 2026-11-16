"""The keyboards on sale at Swedish shops, from Prisjakt's listings (training/sources/keyboard-catalog-*.csv: Prisjakt
compares the normal Swedish retailers: Inet, Webhallen, Komplett, Elgiganten, NetOnNet, Proshop, MediaMarkt, Kjell &
Company, Dustin and more), and what the product needs to build and read each: its size, whether it is sold with Nordic
legends, its switches, and the layout and factory look the library holds for it, or the standard ISO layout that stands
in. The owner, 2026-11-16: "all keyboard currently sold at all normal swedish retailers should work out of the box, with
things changed with them ofcourse".

    python3 keyboard-from-photo/catalog/make-swedish-retail.py      # -> catalog/swedish-retail.json

No network: the listings are the catalogue's snapshot (its date in `about`). A listing that is not a keyboard (a tablet
cover, keycaps, a wrist rest, a numpad, a console's or TV's keyboard) is left out and counted. tests/test_swedish_retail.py
builds every layout the Nordic listings need, in Swedish, and checks the letters Swedish boards have.
"""

import collections
import csv
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
PART = HERE.parent
SOURCES = PART / "training" / "sources"
VOCAB = json.loads((PART / "training" / "reader" / "vocab.json").read_text())["lists"]

NOT_KEYBOARD = re.compile(r"surfplatt|tartarus|keypad|tangentkåpor|keycaps?\b|\bipad\b|galaxy tab|folio|handledsstöd|wrist rest|numerisk|"
                          r"tangentbordsskydd|smart tv|\bps[45]\b|xbox|keyboard cover|skal med tangentbord", re.I)
NORDIC = re.compile(r"nordisk|svensk|ÅÄÖ|\bnordic\b", re.I)
SIZES = [("tkl", r"\btkl\b|tenkeyless|\b80 ?%|\b87\b"), ("96", r"\b96 ?%|\b98 ?%|1800"), ("75", r"\b75 ?%"), ("65", r"\b65 ?%"),
         ("60", r"\b60 ?%|\bmini\b"), ("40", r"\b40 ?%"), ("split", r"\bsplit\b"), ("full", r"\bstandard\b|full ?size|fullstor|\b100 ?%")]
FORM = {"tkl": "tkl", "75_percent": "75", "65_percent": "65", "full_size": "full", "60_percent": "60", "96_percent": "96",
        "split": "split", "40_percent": "40", "alice_70_percent": "alice"}
# the stand-in layout for a size when the library has no product layout for the board (Nordic ISO)
STANDARD_ISO = {"full": "qmk:fullsize_iso", "tkl": "qmk:tkl_iso", "75": "qmk:75_iso", "65": "qmk:65_iso", "60": "qmk:60_iso",
                "96": "qmk:96_iso"}
CODE = re.compile(r"^(?=.*\d)(?=.*[a-z])[a-z0-9+-]{2,}$")   # a model code: G915, K2, Q1, K120 (a letter and a digit)


def tokens(text):
    return [t for t in re.split(r"[^a-z0-9+]+", text.lower()) if t]


def size_of(row):
    if FORM.get(row["form_factor"]):
        return FORM[row["form_factor"]]
    text = row["notes"] + " " + row["model"]
    for size, pattern in SIZES:
        if re.search(pattern, text, re.I):
            return size
    return None


def switches_of(row):
    text = row["notes"] + " " + row["switch_type"] + " " + row["model"]
    if re.search(r"mekanisk|mechanical|optisk", text, re.I):
        return "mechanical"
    if re.search(r"scissor|saxs", text, re.I):
        return "scissor"
    if re.search(r"membran|membrane|dome", text, re.I):
        return "membrane"
    return None


def looks_index():
    """Each factory look's brand, model codes, layout and ISO layout (catalog/looks.json)."""
    out = []
    for model in json.loads((HERE / "looks.json").read_text())["models"]:
        for board in model["boards"]:
            words = tokens(board["product"].split("(")[0])
            codes = [w for w in words[1:] if CODE.match(w)]
            if codes:
                out.append({"catalogId": model["catalogId"], "product": board["product"].split(" (")[0], "brand": words[0],
                            "codes": codes, "words": words, "ref": board["layout"]["ref"], "isoRef": board["layout"].get("isoRef")})
    return out


def product_refs():
    """The vocab's product layouts by brand and model codes (catalog:<brand>-<model>[-iso])."""
    out = []
    for ref in VOCAB["ref"]:
        if ref.startswith("catalog:") and "apple" not in ref:
            words = ref.split(":", 1)[1].split("-")
            if any(CODE.match(w) for w in words[1:]):          # every word of the model must be in the listing: K1 Max is not K1 Pro
                out.append({"ref": ref, "brand": words[0], "codes": [w for w in words[1:] if w != "iso"], "iso": ref.endswith("-iso")})
    return out


SMALLER = {"tkl", "tenkeyless", "mini", "compact"}           # a listing's smaller version: the full-size layout is not it


def matches(name_words, brand, item):
    smaller = SMALLER & set(name_words)
    return (item["brand"] == brand and all(c in name_words for c in item["codes"])
            and smaller <= set(item.get("words", item["codes"])))


def main():
    snapshot = sorted(SOURCES.glob("keyboard-catalog-*.csv"))[-1]
    rows = [r for r in csv.DictReader(snapshot.open()) if "prisjakt" in (r["source_url"] + r["sources"]).lower()]
    looks, refs = looks_index(), product_refs()
    listings, left_out = [], collections.Counter()
    for r in rows:
        if NOT_KEYBOARD.search(r["notes"] + " " + r["model"]):
            left_out["not a keyboard"] += 1
            continue
        brand = tokens(r["brand"])[0] if tokens(r["brand"]) else ""
        words = tokens(r["brand"] + " " + r["model"])
        nordic = r["nordic_available"] == "TRUE" or "ISO-Nordic" in r["layouts"] or bool(NORDIC.search(r["notes"]))
        size = size_of(r)
        look = next((x for x in looks if matches(words, brand, x)), None)
        product = [x for x in refs if matches(words, brand, x) and (x["iso"] or not nordic)]   # Nordic legends need an ISO layout
        product = max(product, key=lambda x: (x["iso"] == nordic, len(x["codes"])))["ref"] if product else None
        if look and not product:
            product = look["isoRef"] if nordic and look.get("isoRef") else None if nordic else look["ref"]
        stand_in = STANDARD_ISO.get(size) if nordic else None
        listings.append({"prisjakt": r["source_url"].rsplit("=", 1)[-1], "url": r["source_url"], "brand": r["brand"], "name": r["model"],
                         "nordic": nordic, "layoutsSold": [x for x in r["layouts"].split(";") if x], "size": size,
                         "switches": switches_of(r), "gaming": "Gamingtangentbord" in r["notes"],
                         "wireless": bool(re.search(r"trådlös|wireless|bluetooth", r["notes"] + r["connection"] + r["model"], re.I)),
                         "withMouse": bool(re.search(r"muspaket|\bmus\b|mouse|combo|kombination", r["notes"] + " " + r["model"], re.I)),
                         "look": look["catalogId"] if look else None, "layoutRef": product,
                         "builtAs": product or stand_in, "builtFrom": "product" if product else "standard" if stand_in else None})
    nordic = [x for x in listings if x["nordic"]]
    count = lambda xs, k: dict(collections.Counter(str(x[k]) for x in xs).most_common())   # noqa: E731
    about = {
        "what": "Keyboards on sale at Swedish shops (Prisjakt's listings), what each is and what the product builds it as.",
        "snapshot": snapshot.name, "listings": len(listings), "leftOut": dict(left_out), "nordic": len(nordic),
        "nordicBy": {"size": count(nordic, "size"), "switches": count(nordic, "switches"), "builtFrom": count(nordic, "builtFrom"),
                     "brand": dict(collections.Counter(x["brand"] for x in nordic).most_common(25))},
        "fields": "prisjakt: the listing's id; nordic: sold with Nordic (Swedish/Finnish, Norwegian, Danish) legends; size: full, tkl, "
                  "96, 75, 65, 60, 40, split, alice or null (not in the listing); look: catalog/looks.json's model when the board is "
                  "one; layoutRef: the library's own layout for it; builtAs: that layout, else the standard ISO layout of its size "
                  "(Nordic listings), else null (size unknown: the reader's free key array reads it from the photo)",
        "made": "catalog/make-swedish-retail.py; never by hand",
    }
    (HERE / "swedish-retail.json").write_text(json.dumps({"about": about, "listings": listings}, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(about, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
