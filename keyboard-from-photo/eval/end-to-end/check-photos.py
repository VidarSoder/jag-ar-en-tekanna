"""The chain checked on many photos that nobody labelled: each photo through step 1 and pass 2 (chain.py), the
built keyboard put back on it, and the aligner's cap-top marks set against the layout's fitted keys. Without
a reference the marks are the only witness: where the layout puts keys the marks do not confirm, the chain
may be making keys up; where marks find no key, it may be leaving real keys out.

    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/end-to-end/check-photos.py <photo or folder> [...] --reader r6-m11 [--aligner a1 --keys k3] --out <folder>

--reader may name several step-1 runs (t11,t15,t17,t14: chain.Teachers, the live chain); --free also lays the free key
array and places keys "auto" as the live chain does; --descriptions <folder> keeps each photo's auto description there
(<stem>.json, as score.py's DESCRIPTIONS), to build and look at the model beside its photo.

Writes <out>/checked.jsonl (per photo: what step 1 read and how sure, the agreement, keys without a mark,
marks without a key, the legends pass 2 wrote in, the verdict), <out>/summary.json, and <out>/sheets/<name>.jpg:
the photo with the layout's keys (green: a mark confirmed it, magenta: none did), the marks no key took
(orange dots) and the built model's outline (cyan). The verdict: "agrees" (agreement at least AGREES), "review"
(below it), "failed" (the chain could not read or build it). Photos are read, never copied or labelled.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import chain  # noqa: E402
from builder import Builder  # noqa: E402

AGREES = 0.8
PHOTOS = (".jpg", ".jpeg", ".png", ".webp")


def photos_in(paths):
    out = []
    for p in map(Path, paths):
        out += sorted(f for f in p.rglob("*") if f.suffix.lower() in PHOTOS) if p.is_dir() else [p]
    return out


def sheet(path, photo, got, width=1400):
    s = width / photo.width
    canvas = photo.resize((width, round(photo.height * s))).convert("RGBA")
    over = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    if got.get("silhouette") is not None:
        sil = Image.fromarray(got["silhouette"].astype(np.uint8) * 255).resize(canvas.size, Image.NEAREST)
        edge = Image.fromarray((np.asarray(sil.filter(ImageFilter.FIND_EDGES)) > 0).astype(np.uint8) * 255)
        over.paste((40, 220, 255, 255), mask=edge)
    pass2 = "secondPass" in got
    for k in got["keys"]:
        quad = k.get("fitQuad") if pass2 else k.get("quad")
        if quad:
            ok = k.get("onMark", True)
            d.polygon([tuple(np.asarray(p) * s) for p in quad], outline=(40, 210, 90, 255) if ok else (255, 40, 255, 255),
                      fill=None if ok else (255, 40, 255, 60), width=2)
    fitted = [k for k in got["keys"] if k.get("fitCentre")] if pass2 else []
    centres = np.array([k["fitCentre"] for k in fitted]).reshape(-1, 2)
    pitch = np.median([np.ptp(np.asarray(k["fitQuad"])[:, 0]) / max(0.2, k["u"][2] - chain.GAP_U) for k in fitted]) if fitted else 0
    for m in got.get("marksPx") or []:
        if not len(centres) or np.linalg.norm(centres - m, axis=1).min() > chain.MATCH * pitch:   # a mark no key took
            x, y = np.asarray(m) * s
            d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(255, 150, 0, 255))
    out = Image.alpha_composite(canvas, over).convert("RGB")
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path, quality=82)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("photos", nargs="+", help="photos or folders of photos")
    ap.add_argument("--reader", default="r6-m11")
    ap.add_argument("--aligner", default="a1")
    ap.add_argument("--keys", default="k3")
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-sheets", action="store_true")
    ap.add_argument("--free", action="store_true", help="also the free key array; keys placed auto, as the live chain")
    ap.add_argument("--descriptions", help="a folder for each photo's auto description")
    ap.add_argument("--device", default="cpu", help="where the networks run (mps: the Studio's GPU, as score.py --device)")
    a = ap.parse_args()
    if "," in a.reader:                                       # several step-1 runs as one teacher
        readers = chain.Teachers(a.reader.split(","), a.aligner or None, a.keys or None, device=a.device)
    else:
        readers = chain.Readers(a.reader, a.aligner or None, a.keys or None, device=a.device)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows, started = [], time.time()
    with Builder() as builder, (out / "checked.jsonl").open("w") as f:
        for path in photos_in(a.photos):
            photo = Image.open(path).convert("RGB")
            try:
                got = chain.run_best(photo, readers, builder, pass2=bool(a.aligner), free=a.free)
            except Exception as err:                         # noqa: BLE001 - said and counted, as the page would show its standard keyboard
                row = {"photo": str(path), "verdict": "failed", "why": f"{type(err).__name__}: {err}"[:300]}
            else:
                second = got.get("secondPass", {})
                keys = [k for k in got["keys"] if "onMark" in k]
                row = {"photo": str(path), "read": got["reading"]["picked"], "sure": got["reading"]["sure"],
                       "keys": len(got["keys"]), **{k: second.get(k) for k in ("agreement", "keysOnMarks", "marksOnKeys", "marks")},
                       "keysWithoutMark": sum(not k["onMark"] for k in keys),
                       "legendsSeen": sum(1 for p in (got["description"].get("provenance") or {}).values() if isinstance(p, dict) and p.get("source") == "seen"),
                       "verdict": "agrees" if second.get("agreement", 0) >= AGREES else "review"}
                for key in ("teacher", "splitPlaced"):       # which teacher's reading (and why), the halves placed (split_place.py)
                    if got.get(key):
                        row[key] = got[key]
                for where, key in ((got, "mediaRow"), ((got.get("free") or {}).get("how") or {}, "freeMediaRow")):   # media_row.py's icons written in
                    if where.get("mediaRow"):
                        row[key] = where["mediaRow"]
                if not a.no_sheets:
                    sheet(out / "sheets" / f"{path.stem}.jpg", photo, got)
                if a.descriptions:                           # the auto placing: free where it does not trust the layout
                    fr = got.get("free") or {}
                    free_won = a.free and "description" in fr and not (fr.get("how") or {}).get("library", True)
                    row["placing"] = "free" if free_won else "layout"
                    d = Path(a.descriptions) / f"{path.stem}.json"
                    d.parent.mkdir(parents=True, exist_ok=True)
                    d.write_text(json.dumps({"id": path.stem, "placing": row["placing"],
                                             "caseShaped": (fr if free_won else got).get("caseShaped"),   # every try's outline
                                             "description": fr["description"] if free_won else got["description"]}))
            rows.append(row)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{path.name:50} {row['verdict']:7} agreement {row.get('agreement')} read {(row.get('read') or {}).get('ref')}", flush=True)
    done = [r for r in rows if r["verdict"] != "failed"]
    summary = {"label": readers.label, "photos": len(rows), "agrees": sum(r["verdict"] == "agrees" for r in rows),
               "review": sum(r["verdict"] == "review" for r in rows), "failed": sum(r["verdict"] == "failed" for r in rows),
               "agreement": round(float(np.mean([r["agreement"] or 0 for r in done])), 4) if done else None,
               "keysWithoutMark": sum(r["keysWithoutMark"] for r in done), "seconds": round(time.time() - started)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
