"""Score the whole chain on the 3D reference boards: each board's gold photo through step 1 (and pass 2),
the built keyboard put back on the photo, and compared with the board as it really is (its hand-fitted
keys, eval/references/boards/<id>/keys.json, and the true description in reference.json).

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/end-to-end/score.py --reader r3 [--aligner a1 --keys k3] [--boards id ...]

Writes results/<label>.json (label: reader[+aligner][+key reader]): the totals over the public and the
private boards and every board's numbers; and sheets/<label>/<id>.jpg (not in git): the photo with the
real keys (green: found, orange: missed), the keys the chain made up (magenta), wrong legends (red), and
the built model's outline (cyan). A private board (eval/gold/private, on the owner's Mac only) is scored
when its photo is here; its sheet is drawn without the photo, and it is never committed or shown.

Per board, three placings of the chain's keys are scored:
- camera: where step 1 alone puts them (the built cap tops through the camera from its four corners);
- fit: where pass 2 puts them (the aligner's marks and the layout fitted to them), with --aligner;
- aligned: the camera or fit placing moved by the homography that lays it best on the real keys, whichever
  finds the most (what the layout gets right whatever placed it; a diagnosis, not the chain's output);
- free, with --free: the free key array (free_keys.py, docs/free-shapes.md stage A): the keys the step-1 run's key
  head finds, built as their own board and drawn back through the camera on its case; where it cannot be made, the
  fit placing (as the page would fall back);
- auto, with --free: the layout's (fit) where it explains the found keys (free_keys.LIBRARY_SHARE), else free.
The headline per placing, "e2e", is the mean of four shares, each 0-1: keys (F1 of found and made up),
sizes right and legends right (both per real key, a missed key counting as wrong), and the built model's
outline (IoU with the gold mask). Made-up keys and invented legends are reported beside it.
"""

import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
PART = HERE.parents[1]
sys.path.insert(0, str(HERE))
import chain  # noqa: E402
import matching  # noqa: E402
from builder import Builder  # noqa: E402

REFS = PART / "eval" / "references"
GOLD = PART / "eval" / "gold"
spec = importlib.util.spec_from_file_location("fitted", REFS / "measuring" / "keys.py")
fitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fitted)


def placing(fit):
    """keys.json's placing g, as measuring/keys.py's to_straight takes it."""
    return [fit["pxPerU"], np.radians(fit["angleDeg"]), *fit["shiftPx"], fit.get("yScale", 1.0), *fit.get("perspective", [])]


def straightening(fit):
    """Photo px -> straightened px (keys.json's photoToStraight, or the outline it was made from)."""
    if "photoToStraight" in fit:
        return np.array(fit["photoToStraight"])
    w, h = fit["straightenedPx"]
    return fitted.homography(np.array(fit["corners"], float), np.array([[0, 0], [w, 0], [w, h], [0, h]], float))


def gold_entry(id_):
    gold = json.loads((GOLD / "gold.json").read_text())
    for group in ("keyboards", "wide", "private"):
        for e in gold.get(group, []):
            if e["id"] == id_:
                return e, group == "private"
    return None, False


def reference_keys(folder, builder):
    """The board's real keys in photo px: each key's cap top (its first rectangle less the gap round a cap)
    and centre where the hand fit puts them, its axes (photo px per u along and across at its centre), size
    in u, the legends its cap shows (a worn legend shows nothing) and its cap colour (the builder's, from
    the reference description)."""
    fit = json.loads((folder / "keys.json").read_text())
    kb = json.loads((folder / "reference.json").read_text())["keyboard"]
    units = folder / "key-units.json"            # the keys' size in u where the reference draws them as seen (welled boards)
    units = json.loads(units.read_text())["keys"] if units.exists() else None
    assert units is None or [u["label"] for u in units] == [k["label"] for k in fit["keys"]], folder
    out = []
    for n, (key, desc) in enumerate(zip(fit["keys"], kb["keys"])):
        part = fit["bodies"][key["body"]] if "bodies" in fit else fit
        g, back = placing(part), np.linalg.inv(straightening(part))
        to_photo = lambda uv: fitted.apply_h(back, fitted.to_straight(fitted.turn(uv, key.get("r", 0), key.get("rx", 0), key.get("ry", 0)), g))  # noqa: E731
        x, y, w, h = fitted.rects(key)[0]
        quad = to_photo([[x + chain.GAP_U / 2, y + chain.GAP_U / 2], [x + w - chain.GAP_U / 2, y + chain.GAP_U / 2],
                         [x + w - chain.GAP_U / 2, y + h - chain.GAP_U / 2], [x + chain.GAP_U / 2, y + h - chain.GAP_U / 2]])
        cx, cy = chain.turned_centre({k: key[k] for k in ("x", "y", "w", "h", "x2", "y2", "w2", "h2") if k in key})
        c, ax, ay = fitted.apply_h(back, fitted.to_straight(np.array([[cx, cy], [cx + 1, cy], [cx, cy + 1]]), g))
        legend = desc.get("legend") or {}
        worn = legend.get("worn")
        shows = lambda which: "" if worn == "all" or (worn == "main" and which == "main") else (legend.get(which) or "")  # noqa: E731
        cap = builder.call({"op": "keyColours", "description": kb, "key": desc})["colours"][0]
        size = units[n] if units else key
        out.append({"label": key["label"], "w": size["w"], "h": size["h"], "quad": quad.tolist(), "centre": c.tolist(),
                    "axes": np.c_[ax - c, ay - c].tolist(), "main": shows("main"), "shift": shows("shift"), "cap": cap,
                    "extra": [] if worn == "all" else [v for v in [*(legend.get("extra") or []), legend.get("altgr"), legend.get("front")] if v]})
    return out


def mask_iou(pred, gold_mask, hidden):
    """IoU of a predicted mask (any size) with the gold mask, both at the predicted mask's size; where
    something else hides the board (gold ignore boxes) left out on both sides."""
    size = (pred.shape[1], pred.shape[0])
    g = np.asarray(gold_mask.resize(size, Image.NEAREST)) > 127
    keep = ~np.asarray(hidden.resize(size, Image.NEAREST))
    return round(float((pred & g & keep).sum() / max(1, ((pred | g) & keep).sum())), 4)


def hidden_of(entry, size):
    hidden = Image.new("1", size, 0)
    w, h = size
    for x0, y0, x1, y1 in entry.get("ignore", []):
        ImageDraw.Draw(hidden).rectangle([x0 * w, y0 * h, x1 * w, y1 * h], fill=1)
    return hidden


def e2e(m, outline):
    """The headline: the mean of keys (F1), sizes right and legends right (per real key) and the outline."""
    parts = [m["f1"], m["sizeRightOfRef"], m["legendRight"] if m["legendRight"] is not None else m["f1"], outline]
    return round(float(np.mean(parts)), 4)


PROFILES = ("oem", "cherry", "sa", "dsa", "xda", "kat", "mt3", "low-profile", "chiclet")   # step 1's (gold's) names
SAME_PROFILE = {"cherry": "oem"}                           # training/reader/vocab.py: a photo cannot tell them apart


def looks(got, kb, outline):
    """How the built keyboard looks against the reference, beside e2e (which counts keys, sizes, legends and the
    outline): the profile step 1 read (right or not; only where the reference's profile is one of step 1's names),
    the case colour step 1 read and the built caps' colour (mean RGB error, 0-1), and the outline. The headline
    `looks` is the mean of profile right, 1 - case colour error, 1 - cap colour error and the outline, over what the
    board has. Since 2026-11-16 (the owner handed over the product: what it looks like counts as well)."""
    same = lambda p: SAME_PROFILE.get(p, p)                  # noqa: E731
    ref_profile = (kb.get("keycaps") or {}).get("profile")
    read = got["reading"]["picked"].get("profile")
    out = {"profileRight": (same(read) == same(ref_profile)) if ref_profile in PROFILES else None}
    case_ref, case_read = (kb.get("case") or {}).get("colour"), (got["reading"].get("colours") or {}).get("case")
    out["caseColourErr"] = round(float(np.abs(matching.rgb(case_read) - matching.rgb(case_ref)).mean()), 4) \
        if isinstance(case_ref, str) and isinstance(case_read, str) else None
    parts = [float(out["profileRight"]) if out["profileRight"] is not None else None,
             1 - out["caseColourErr"] if out["caseColourErr"] is not None else None, None, outline]
    out["parts"] = parts
    return out


def board(folder, readers, builder, sheet_dir, pass2, which="all", readings=None, free=False):
    id_ = folder.name
    entry, private = gold_entry(id_)
    if (which == "public" and private) or (which == "private" and not private):
        return None
    base = GOLD / ("private" if private else "")
    photo_file, mask_file = base / "photos" / f"{id_}.jpg", base / "masks" / f"{id_}.png"
    if entry is None or not photo_file.exists() or not mask_file.exists() or (readings is not None and id_ not in readings):
        return None
    photo = Image.open(photo_file).convert("RGB")
    gold_mask = Image.open(mask_file).convert("L")
    hidden = hidden_of(entry, photo.size)
    ref = reference_keys(folder, builder)
    try:
        got = chain.run_best(photo, readers, builder, pass2, reading=None if readings is None else readings[id_], free=free)
    except Exception as err:                                  # noqa: BLE001 - the page would show its standard keyboard: nothing of this board
        m, _ = matching.compare(ref, [], [])
        m["e2e"] = 0.0
        why = f"{type(err).__name__}: {err}"[:300]
        print(f"{id_}: the chain failed: {why}", flush=True)
        return {"id": id_, "private": private, "failed": why, "modelIoU": 0.0, "quadIoU": 0.0,
                "placings": {how: m for how in (("camera", "fit", "aligned") if pass2 else ("camera", "aligned")) + (("free", "auto") if free else ())}}
    keys = got["keys"]
    centres = {"camera": [k.get("centre") for k in keys]}
    if "secondPass" in got:
        centres["fit"] = [k.get("fitCentre") for k in keys]
    ref_c, ref_ax = [k["centre"] for k in ref], [k["axes"] for k in ref]
    found = lambda cs: len(matching.match(ref_c, ref_ax, cs)) if cs is not None else -1   # noqa: E731
    options = [cs for how in ("camera", "fit") if how in centres for cs in (centres[how], matching.aligned(ref_c, ref_ax, centres[how]))]
    centres["aligned"] = max(options, key=found)               # the best of the placings, each moved or not
    w, h = photo.size
    quad = Image.new("L", photo.size, 0)
    ImageDraw.Draw(quad).polygon([tuple(p) for p in got["reading"]["cornersPx"]], fill=255)
    outline = {**({"readMaskIoU": mask_iou(got["caseMask"], gold_mask, hidden)} if got.get("caseMask") is not None else {}),
               "modelIoU": mask_iou(got["silhouette"], gold_mask, hidden),
               "quadIoU": mask_iou(np.asarray(quad.resize(got["silhouette"].shape[::-1])) > 127, gold_mask, hidden)}
    row = {"id": id_, "private": private, "reading": got["reading"]["picked"], "sure": got["reading"]["sure"],
           "reference": reference_of(folder),
           "focalFound": got["focalFound"] is not None, **outline, "placings": {},
           **({"corners": {k: got["reading"][k] for k in ("cornersFrom", "guard", "peakMass") if k in got["reading"]}} if "guard" in got["reading"] else {})}
    if "secondPass" in got:
        row["secondPass"] = got["secondPass"]
    if "teacher" in got:                                   # chain.Teachers: which step-1 run's reading was kept
        row["teacher"] = got["teacher"]
    for where, key in ((got, "caseShaped"), (got.get("free") or {}, "freeCaseShaped")):
        if "caseShaped" in where:                          # mask_case: the case shaped by step 1's mask, each try's outline on gold
            tried = where.pop("caseTries", None) or []
            row[key] = {**where["caseShaped"], "goldIoU": [mask_iou(t, gold_mask, hidden) if t is not None else None for t in tried]}
    if "caseGrown" in got:                                 # chain.grown_case: the case grown to the marks
        row["caseGrown"] = got["caseGrown"]
    if "halfRow" in got:                                   # chain.top_row: the top row measured, and halved where it is half height
        row["halfRow"] = got["halfRow"]
    if got.get("accents"):                                 # chain.with_accents: accent caps written in (ACCENTS)
        row["accents"] = got["accents"]
    if got.get("splitPlaced"):                             # chain split_place: the halves moved where the fit lays them
        row["splitPlaced"] = got["splitPlaced"]
    if got.get("mediaRow"):                                # chain media_row: a media row's icons written in (MEDIA_ROW)
        row["mediaRow"] = got["mediaRow"]
    if "lettersSay" in got:                                # the language the key reader's letters name (recorded, chain.py)
        row["lettersSay"] = got["lettersSay"]
    if "languageFromLetters" in got:                       # chain.language_from_letters: the language the key reader's letters name
        row["languageFromLetters"] = got["languageFromLetters"]
        reads = [k for k in keys if k.get("read")]
        row["keysRead"] = len(reads)
    row["looksRead"] = looks(got, json.loads((folder / "reference.json").read_text())["keyboard"], outline["modelIoU"])
    placed = {how: (keys, cs, outline["modelIoU"]) for how, cs in centres.items()}
    if free:
        fr = got.get("free") or {"failed": "no key head"}
        base = "fit" if "fit" in placed else "camera"
        if "keys" in fr:
            placed["free"] = (fr["keys"], [k.get("centre") for k in fr["keys"]], mask_iou(fr["silhouette"], gold_mask, hidden))
            row["free"] = fr["how"]
        else:
            placed["free"] = placed[base]
            row["free"] = {"failed": fr["failed"], **({"how": fr["how"]} if "how" in fr else {})}
        placed["auto"] = placed[base] if row["free"].get("library", True) else placed["free"]
    if os.environ.get("DESCRIPTIONS"):                     # the auto placing's keyboard/1 description, for looking at the built model
        free_won = free and not row["free"].get("library", True) and "description" in (got.get("free") or {})
        auto_desc = got["free"]["description"] if free_won else got["description"]
        where = Path(os.environ["DESCRIPTIONS"]) / f"{id_}.json"
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text(json.dumps({"id": id_, "placing": "free" if free_won else "layout", "description": auto_desc}))
    drawn = None
    for how, (ks, cs, iou) in placed.items():
        chain_keys = [{"w": k["u"][2], "h": k["u"][3], "main": k["main"], "shift": k["shift"], "cap": k["cap"], "centre": c} for k, c in zip(ks, cs)]
        pairs = matching.match(ref_c, ref_ax, cs)
        m, made_up = matching.compare(ref, chain_keys, pairs)
        m["e2e"] = e2e(m, iou)
        m["modelIoU"] = iou
        lk = row["looksRead"]["parts"][:2] + [1 - m["capColourErr"] if m.get("capColourErr") is not None else None, iou]
        m["looks"] = round(float(np.mean([v for v in lk if v is not None])), 4)
        if readers.keys is not None and how == "fit":           # the layout's own legends, before pass 2 patched them
            plain, _ = matching.compare(ref, [{**c, "main": k["layoutMain"], "shift": k["layoutShift"]} for c, k in zip(chain_keys, keys)], pairs)
            m["layoutLegends"] = {f: plain[f] for f in ("legendRight", "legendsInvented", "legendsPrinted", "inventedShare")}
        row["placings"][how] = m
        if how == "auto":                                    # per reference key, for tuning what the chain writes in (keyRows)
            row["keyRows"] = key_rows(ref, ks, pairs)
        if how == ("free" if "free" in placed else "fit" if "fit" in centres else "camera"):
            drawn = (how, pairs, made_up, ks)
    if "secondPass" in got and readers.keys is not None:   # the key reader's colours, as read (not built)
        pairs = matching.match(ref_c, ref_ax, centres["fit"])
        errs = [float(np.abs(matching.rgb(keys[c]["read"]["cap"]) - matching.rgb(ref[r]["cap"])).mean()) for r, c in pairs if keys[c].get("read")]
        row["readCapColourErr"] = round(float(np.mean(errs)), 4) if errs else None
    if sheet_dir:
        draw_sheet(sheet_dir / ("private" if private else "") / f"{id_}.jpg", None if private else photo, photo.size, ref, keys, got, drawn, row)
    return row


KEY_ROW = ["label", "refMain", "refShift", "main", "shift", "layoutMain", "layoutShift", "readMain", "pMain", "readShift", "pShift", "styleP",
           "refCap", "cap", "readCap"]


def key_rows(ref, keys, pairs):
    """Per reference key (KEY_ROW, 2026-11-16): what its cap shows, what the chain drew on the key matched to it (None:
    missed), the layout's legend there and the key reader's reading and how sure it was; since 2026-11-24 also the
    cap's colour on the reference, as built and as the key reader read it (for an accent-colour rule). With these, the rules for
    writing in moved caps, blanks and a person's own print (chain.patched, free_keys.legend_for) are tuned offline."""
    got = {r: c for r, c in pairs}
    out = []
    for r, k in enumerate(ref):
        c = keys[got[r]] if r in got else None
        read = (c or {}).get("read") or {}
        out.append([k["label"], k["main"], k["shift"], *((c["main"], c["shift"]) if c else (None, None)),
                    (c or {}).get("layoutMain"), (c or {}).get("layoutShift"),
                    *(read.get("main") or [None, None]), *(read.get("shift") or [None, None]), read.get("styleP"),
                    k.get("cap"), (c or {}).get("cap"), read.get("cap")])
    return out


def draw_sheet(path, photo, size, ref, keys, got, drawn, row, width=1400):
    """The photo (none for a private board) with the real keys (green found, orange missed), the made-up
    keys (magenta), wrong legends (the chain's in red) and the built model's outline (cyan)."""
    how, pairs, made_up, keys = drawn
    if how == "free" and "keys" in (got.get("free") or {}):
        got = {**got, "silhouette": got["free"]["silhouette"]}
    s = width / size[0]
    canvas = (photo.copy() if photo else Image.new("RGB", size, (60, 60, 64))).resize((width, round(size[1] * s)))
    over = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    sil = Image.fromarray(got["silhouette"].astype(np.uint8) * 255).resize(canvas.size, Image.NEAREST)
    edge = np.asarray(sil.filter(__import__("PIL.ImageFilter", fromlist=["x"]).FIND_EDGES)) > 0
    over.paste((40, 220, 255, 255), mask=Image.fromarray((edge * 255).astype(np.uint8)))
    got_ref = {r: c for r, c in pairs}
    pt = lambda q: [tuple(np.asarray(p) * s) for p in q]   # noqa: E731
    key = "fitQuad" if how == "fit" else "quad"            # free: its own built keys through its camera
    for i in made_up:
        if keys[i].get(key):
            d.polygon(pt(keys[i][key]), outline=(255, 40, 255, 255), fill=(255, 40, 255, 60), width=2)
    for r, k in enumerate(ref):
        found = r in got_ref
        d.polygon(pt(k["quad"]), outline=(40, 210, 90, 255) if found else (255, 150, 0, 255), fill=None if found else (255, 150, 0, 70), width=2)
        if found:
            c = keys[got_ref[r]]
            if not matching.same_legend(c["main"], k["main"]) and (c["main"] or k["main"]):
                x, y = np.asarray(k["centre"]) * s
                d.text((x - 6, y - 6), (c["main"] or "∅")[:4], fill=(255, 40, 40, 255))
    for p in got["reading"]["cornersPx"]:
        x, y = np.asarray(p) * s
        d.ellipse([x - 5, y - 5, x + 5, y + 5], outline=(40, 220, 255, 255), width=2)
    canvas = Image.alpha_composite(canvas.convert("RGBA"), over).convert("RGB")
    m = row["placings"][how]
    text = (f"{row['id']}  [{how}]  e2e {m['e2e']:.3f}  keys {m['matched']}/{m['refKeys']} found, {m['madeUp']} made up  "
            f"size {m['sizeRight']:.2f}  legends {m['legendRight'] if m['legendRight'] is not None else '-'}  invented {m['legendsInvented']}  "
            f"outline {row['modelIoU']:.3f}  read {row['reading'].get('ref')}")
    band = Image.new("RGB", (canvas.width, 28), (20, 20, 24))
    ImageDraw.Draw(band).text((8, 8), text, fill=(240, 240, 240))
    out = Image.new("RGB", (canvas.width, canvas.height + 28))
    out.paste(band, (0, 0))
    out.paste(canvas, (0, 28))
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path, quality=82)


def totals(rows):
    """Means over boards of each placing's numbers, plus counts of keys made up and legends invented."""
    if not rows:
        return {}
    out = {"boards": len(rows), "failed": sum(bool(r.get("failed")) for r in rows), "modelIoU": round(float(np.mean([r["modelIoU"] for r in rows])), 4),
           "quadIoU": round(float(np.mean([r["quadIoU"] for r in rows])), 4)}
    lr = [r["looksRead"] for r in rows if "looksRead" in r]
    pr = [x["profileRight"] for x in lr if x["profileRight"] is not None]
    ce = [x["caseColourErr"] for x in lr if x["caseColourErr"] is not None]
    if lr:
        out["profileRight"] = {"boards": len(pr), "share": round(float(np.mean(pr)), 4) if pr else None}
        out["caseColourErr"] = round(float(np.mean(ce)), 4) if ce else None
    reads = [r["readMaskIoU"] for r in rows if r.get("readMaskIoU") is not None]
    if reads:                                              # step 1's own case mask against gold: what an outline could reach
        out["readMaskIoU"] = round(float(np.mean(reads)), 4)
    shaped = [r for r in rows if (r.get("caseShaped") or {}).get("kept") or (r.get("freeCaseShaped") or {}).get("kept")]
    out["caseShaped"] = len(shaped)
    for how in ("camera", "fit", "aligned", "free", "auto"):
        ms = [r["placings"][how] for r in rows if how in r["placings"]]
        if not ms:
            continue
        mean = lambda k: round(float(np.mean([m[k] for m in ms if m.get(k) is not None])), 4) if any(m.get(k) is not None for m in ms) else None  # noqa: E731
        legends = {}
        for m in ms:
            for k, (r, n) in m["legends"].items():
                legends.setdefault(k, [0, 0])
                legends[k][0] += r
                legends[k][1] += n
        layout = [m["layoutLegends"] for m in ms if "layoutLegends" in m]
        out[how] = {"boards": len(ms), **{k: mean(k) for k in ("e2e", "looks", "recall", "precision", "f1", "sizeRight", "sizeRightOfRef", "legendRight", "inventedShare", "capColourErr", "modelIoU")},
                    **({"layoutLegendRight": round(float(np.mean([v["legendRight"] for v in layout if v["legendRight"] is not None])), 4),
                        "layoutLegendsInvented": sum(v["legendsInvented"] for v in layout)} if layout else {}),
                    "madeUpKeys": sum(m["madeUp"] for m in ms), "refKeys": sum(m["refKeys"] for m in ms), "chainKeys": sum(m["chainKeys"] for m in ms),
                    "legendsInvented": sum(m["legendsInvented"] for m in ms), "legendsPrinted": sum(m["legendsPrinted"] for m in ms),
                    "legends": {k: round(r / max(1, n), 4) for k, (r, n) in sorted(legends.items())},
                    "boardsWithMadeUpKeys": sum(m["madeUp"] > 0 for m in ms)}
    second = [r["secondPass"] for r in rows if "secondPass" in r]
    if second:
        out["agreement"] = round(float(np.mean([s["agreement"] for s in second])), 4)
    reads = [r["readCapColourErr"] for r in rows if r.get("readCapColourErr") is not None]
    if reads:
        out["readCapColourErr"] = round(float(np.mean(reads)), 4)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reader", default="r3", help="the step-1 run (training/runs/<name>), or several joined by commas "
                    "(chain.Teachers: the reading whose pass 2 lays the most keys on the marks is kept)")
    ap.add_argument("--aligner", help="pass 2's aligner run, e.g. a1")
    ap.add_argument("--keys", help="pass 2's key reader run, e.g. k3")
    ap.add_argument("--boards", nargs="*", help="only these reference ids")
    ap.add_argument("--no-sheets", action="store_true")
    ap.add_argument("--free", action="store_true", help="also the free key array from the step-1 run's key head (placings free, auto)")
    ap.add_argument("--set", choices=("all", "public", "private"), default="all", help="which boards (the private ones only where their photos are)")
    ap.add_argument("--device", help="where the networks run: cpu, or cuda (the RTX 5070; check-run.sh); default cuda where there is one")
    ap.add_argument("--out", help="the summary file (default results/<label>.json)")
    ap.add_argument("--step1", help="step 1 read elsewhere (training/real/read-step1.py's file, by photo id): --reader names which "
                    "reader's reading to take, or 'consensus' for the fields the pseudo-labels settle on (training/real/labelling); "
                    "<reader>@peak takes its corners decoded round each heat map's peak (cornersPeak) in place of the soft-argmax, "
                    "<reader>@mask the peak's only where its quad covers the reader's own mask better (labelling/fields.py best_corners)")
    ap.add_argument("--merge", nargs="+", metavar="PART", help="join summary files of one label scored apart (public on one Mac, private on another) into --out")
    a = ap.parse_args()
    if a.merge:
        parts = [json.loads(Path(f).read_text()) for f in a.merge]
        assert len({p["label"] for p in parts}) == 1, "the parts are not of one label"
        rows = sorted((r for p in parts for r in p["boards"]), key=lambda r: r["id"])
        write(Path(a.out or HERE / "results" / f"{parts[0]['label']}.json"), parts[0]["label"], rows, sum(p["seconds"] for p in parts))
        return
    readings = None
    if a.step1:
        sys.path.insert(0, str(PART / "training" / "real"))
        from labelling import fields
        rows1 = [json.loads(line) for line in Path(a.step1).read_text().splitlines() if line.strip()]
        name, _, decode = a.reader.partition("@")             # <reader>@peak: its corners decoded round each heat map's peak
        readings = {r["id"]: fields.chain_reading(r) if name == "consensus" else r["readers"][name] for r in rows1 if "readers" in r}
        if decode == "peak":
            readings = {k: {**v, "corners": v["cornersPeak"]} for k, v in readings.items()}
        elif decode == "mask":
            readings = {k: {**v, "corners": fields.best_corners(v)} for k, v in readings.items()}
    device = a.device or ("cuda" if chain.torch.cuda.is_available() else "cpu")
    if "," in a.reader and readings is None:                # several step-1 runs as one teacher (chain.Teachers)
        readers = chain.Teachers(a.reader.split(","), a.aligner, a.keys, device=device)
    else:
        readers = chain.Readers(a.reader, a.aligner, a.keys, device=device, load_reader=readings is None)
    if a.free:
        readers.label += "+free"
    sheet_dir = None if a.no_sheets else HERE / "sheets" / readers.label
    rows, started = [], time.time()
    with Builder() as builder:
        for folder in sorted((REFS / "boards").iterdir()):
            if a.boards and folder.name not in a.boards:
                continue
            row = board(folder, readers, builder, sheet_dir, bool(a.aligner), a.set, readings, a.free)
            if row is None:
                continue
            rows.append(row)
            if row.get("failed"):
                continue
            how = "free" if "free" in row["placings"] else "fit" if "fit" in row["placings"] else "camera"
            m = row["placings"][how]
            print(f"{row['id']:42} {how:6} e2e {m['e2e']:.3f} found {m['matched']:3}/{m['refKeys']:3} madeUp {m['madeUp']:3} "
                  f"size {m['sizeRight']:.2f} legends {m['legendRight'] if m['legendRight'] is not None else '-'} outline {row['modelIoU']:.3f}", flush=True)
    write(Path(a.out) if a.out else HERE / "results" / f"{readers.label}.json", readers.label, rows, round(time.time() - started))


# Nordic legends (2026-11-16: Swedish boards first, every board Swedish shops sell; catalog/swedish-retail.json): their own
# group in the summary, beside all, public and private
NORDIC = {"sv-SE", "fi-FI", "nb-NO", "da-DK", "nordic"}


def reference_of(folder):
    """The reference's layout ref, standard and legend language, as a row records them."""
    kb = json.loads((folder / "reference.json").read_text())["keyboard"]
    return {**{k: kb.get("layout", {}).get(k) for k in ("ref", "standard")},
            "language": ((kb.get("keycaps") or {}).get("legends") or {}).get("language")}


def nordic(row):
    language = (row.get("reference") or {}).get("language")
    if language is None and (REFS / "boards" / row["id"] / "reference.json").exists():   # rows written before rows had it
        language = reference_of(REFS / "boards" / row["id"])["language"]
    return language in NORDIC


STUDY = {b for m in json.loads((HERE / "study-boards.json").read_text())["models"] for b in m["boards"]}   # the SweClockers top 40


def write(out, label, rows, seconds):
    summary = {"all": totals(rows), "public": totals([r for r in rows if not r["private"]]), "private": totals([r for r in rows if r["private"]]),
               "nordic": totals([r for r in rows if nordic(r)]), "study": totals([r for r in rows if r["id"] in STUDY])}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"label": label, "made": time.strftime("%Y-%m-%d %H:%M"), "seconds": seconds,
                               "summary": summary, "boards": rows}, indent=1, ensure_ascii=False) + "\n")
    for group, s in summary.items():
        if s:
            print(group, json.dumps({how: {k: s[how][k] for k in ("e2e", "recall", "precision", "sizeRight", "legendRight", "madeUpKeys", "legendsInvented")} for how in ("camera", "fit", "aligned", "free", "auto") if how in s},
                                    ensure_ascii=False), "outline", s["modelIoU"])

if __name__ == "__main__":
    main()
