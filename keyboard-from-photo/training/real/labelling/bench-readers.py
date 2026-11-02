"""Which independent reader settles a disputed legend? Every key of the public 3D reference boards
(eval/references: read by eye and fitted to its photo by hand, never trained on) cut where its hand fit puts
its cap top, at its own shape, and read by general vision-language models; scored like
training/keys/score-references.py (characters exact, words without case and in one spelling).

    # 1. the crops and what each cap shows (where the references are; public boards only)
    python keyboard-from-photo/training/real/labelling/bench-readers.py crops --out <folder>
    # 2. one model reads them (on the RTX 5070)
    python keyboard-from-photo/training/real/labelling/bench-readers.py read --crops <folder> --model qwen3-vl-2b
    # 3. the scores (and, with --keys, k3 on the same keys for comparison)
    python keyboard-from-photo/training/real/labelling/bench-readers.py score --crops <folder>

<folder>/truth.jsonl: per key its board, label, legends (main, shift; worn keys left out) and crop file;
<folder>/read-<model>.jsonl: per key what the model said (main, shift, the raw answer, seconds).
"""

import argparse
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

PART = Path(__file__).resolve().parents[3]
REFS = PART / "eval" / "references"
GOLD = PART / "eval" / "gold"
HEIGHT, MAX_ASPECT, MARGIN, GAP_U = 128, 4.0, 1.15, 0.05

MODELS = {                                                  # name -> Hugging Face id (all run by transformers' own classes, no remote code)
    "florence-2-large": "florence-community/Florence-2-large",
    "qwen2.5-vl-3b": "Qwen/Qwen2.5-VL-3B-Instruct",
    "qwen3-vl-2b": "Qwen/Qwen3-VL-2B-Instruct",
    "qwen3-vl-4b": "Qwen/Qwen3-VL-4B-Instruct",
}
PROMPT = ("This is a photo of one keycap from a keyboard. Read the legends printed on it. Reply with JSON only: "
          '{"main": "...", "shift": "..."}. "main" is the main legend (on a two-legend key, the lower one; on a '
          'letter key, the letter as printed); "shift" is the upper legend of a two-legend key, else "". Copy symbols '
          'and words exactly as printed (e.g. "Esc", "Shift", "⌘", "←"). If the cap has no legend, reply {"main": "", "shift": ""}.')


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reference_keys():
    """Every key of the public 3D references whose legends were read: its board, index, label, legends (as
    layout.json has them), the photo, and its cap top as a quad in photo px (back-left first, clockwise)."""
    fitted = load("fitted", REFS / "measuring" / "keys.py")
    gold = json.loads((GOLD / "gold.json").read_text())
    public = {e["id"] for g in ("keyboards", "wide") for e in gold.get(g, [])}
    for folder in sorted((REFS / "boards").iterdir()):
        if folder.name not in public or not (GOLD / "photos" / f"{folder.name}.jpg").exists():
            continue
        layout = json.loads((folder / "layout.json").read_text())
        fit = json.loads((folder / "keys.json").read_text())
        photo = Image.open(GOLD / "photos" / f"{folder.name}.jpg").convert("RGB")
        for body, part in (fit["bodies"].items() if "bodies" in fit else [(None, fit)]):
            g = [part["pxPerU"], np.radians(part["angleDeg"]), *part["shiftPx"], part.get("yScale", 1.0), *part.get("perspective", [])]
            if "photoToStraight" in part:
                to_straight = np.array(part["photoToStraight"])
            else:
                w, h = part["straightenedPx"]
                to_straight = fitted.homography(np.array(part["corners"], float), np.array([[0, 0], [w, 0], [w, h], [0, h]], float))
            back = np.linalg.inv(to_straight)
            for n, k in enumerate(fit["keys"]):
                if k.get("body") != body or k["label"] in layout.get("worn", {}):
                    continue
                x, y, w, h = fitted.rects(k)[0]
                q = fitted.to_straight(np.array([[x + GAP_U / 2, y + GAP_U / 2], [x + w - GAP_U / 2, y + GAP_U / 2],
                                                 [x + w - GAP_U / 2, y + h - GAP_U / 2], [x + GAP_U / 2, y + h - GAP_U / 2]]), g)
                p = np.c_[q, np.ones(4)] @ back.T
                yield {"board": folder.name, "key": n, "label": k["label"], "legend": layout["legends"].get(k["label"]) or {},
                       "photo": photo, "quad": (p[:, :2] / p[:, 2:]).tolist(), "straight": (q, back)}


def crops(a):
    out = Path(a.out)
    (out / "crops").mkdir(parents=True, exist_ok=True)
    rows = []
    for k in reference_keys():
        q, back = k["straight"]
        (x0, y0), (x1, y1) = q.min(0), q.max(0)
        cx, cy, bw, bh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * MARGIN, (y1 - y0) * MARGIN
        W = int(round(HEIGHT * min(MAX_ASPECT, max(1 / MAX_ASPECT, bw / bh))))
        m = back @ np.array([[bw / W, 0, cx - bw / 2], [0, bh / HEIGHT, cy - bh / 2], [0, 0, 1]])
        crop = k["photo"].transform((W, HEIGHT), Image.PERSPECTIVE, tuple((m / m[2, 2]).ravel()[:8]), Image.BICUBIC, fillcolor=(128, 128, 128))
        name = f"{k['board']}--{k['key']}.png"
        crop.save(out / "crops" / name)
        legend = k["legend"]
        rows.append({"board": k["board"], "key": k["key"], "label": k["label"], "main": legend.get("main") or "",
                     "shift": legend.get("shift") or "", "extra": legend.get("extra") or [], "crop": name})
    (out / "truth.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{len(rows)} keys from {len({r['board'] for r in rows})} boards -> {out}")


def answer_of(text):
    """The model's JSON answer (the first {...} in it), else its text as the main legend."""
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            got = json.loads(m.group(0))
            return str(got.get("main") or ""), str(got.get("shift") or "")
        except (json.JSONDecodeError, AttributeError):
            pass
    return text.strip(), ""


class VLM:
    def __init__(self, name, device):
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor
        self.name, self.torch, self.device = name, torch, device
        hub = MODELS[name]
        self.processor = AutoProcessor.from_pretrained(hub)
        if name.startswith("qwen"):
            self.processor.tokenizer.padding_side = "left"
        self.model = AutoModelForImageTextToText.from_pretrained(hub, dtype=torch.bfloat16).to(device).eval()

    def read(self, images):
        torch = self.torch
        if self.name.startswith("florence"):
            inputs = self.processor(text=["<OCR>"] * len(images), images=images, return_tensors="pt").to(self.device, torch.bfloat16)
            with torch.no_grad():
                ids = self.model.generate(**inputs, max_new_tokens=24, num_beams=3, do_sample=False)
            texts = self.processor.batch_decode(ids, skip_special_tokens=True)
            return [(t, *florence_split(t)) for t in texts]
        messages = [[{"role": "user", "content": [{"type": "image", "image": im}, {"type": "text", "text": PROMPT}]}] for im in images]
        inputs = self.processor.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, return_dict=True,
                                                    return_tensors="pt", padding=True).to(self.device)
        with torch.no_grad():
            ids = self.model.generate(**inputs, max_new_tokens=40, do_sample=False)
        texts = self.processor.batch_decode(ids[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)
        return [(t, *answer_of(t)) for t in texts]


def florence_split(text):
    """Florence's OCR is one line of text: two characters read as a shifted pair (upper first), else the main legend."""
    t = text.strip()
    parts = t.split()
    if len(parts) == 2 and all(len(p) == 1 for p in parts):
        return parts[1], parts[0]
    if len(t) == 2 and not t.isalnum():
        return t[1], t[0]
    return t, ""


def read(a):
    import torch
    out = Path(a.crops) / f"read-{a.model}{f'@{a.height}' if a.height else ''}.jsonl"
    done = {(r["board"], r["key"]) for r in map(json.loads, out.open())} if out.exists() else set()
    rows = [r for r in map(json.loads, (Path(a.crops) / a.list).open()) if (r["board"], r["key"]) not in done]
    vlm = VLM(a.model, "cuda" if torch.cuda.is_available() else "cpu")
    started = time.time()
    with out.open("a") as f:
        for i in range(0, len(rows), a.batch):
            batch = rows[i:i + a.batch]
            images = [Image.open(Path(a.crops) / "crops" / r["crop"]).convert("RGB") for r in batch]
            if a.height:                                     # more of the model's image tokens on a small legend
                images = [im.resize((round(im.width * a.height / im.height), a.height), Image.BICUBIC) for im in images]
            t0 = time.time()
            for r, (raw, main, shift) in zip(batch, vlm.read(images)):
                f.write(json.dumps({"board": r["board"], "key": r["key"], "main": main, "shift": shift, "raw": raw[:200],
                                    "seconds": round((time.time() - t0) / len(batch), 3)}, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{i + len(batch)} of {len(rows)}, {(time.time() - started) / (i + len(batch)):.3f} s a key", flush=True)


def score(a):
    sys.path.insert(0, str(PART / "eval" / "end-to-end"))
    import matching
    truth = {(r["board"], r["key"]): r for r in map(json.loads, (Path(a.crops) / "truth.jsonl").open())}
    out = {}
    for path in sorted(Path(a.crops).glob("read-*.jsonl")):
        tally = {f"{w} {g}": [0, 0] for w in ("main", "shift") for g in ("characters", "words")}
        blank = [0, 0]                                       # caps that show nothing: read as nothing
        seconds = []
        for r in map(json.loads, path.open()):
            t = truth.get((r["board"], r["key"]))
            if t is None:
                continue
            seconds.append(r.get("seconds", 0))
            if not t["main"] and not t["shift"] and not t["extra"]:
                blank[0] += not r["main"] and not r["shift"]
                blank[1] += 1
                continue
            for which in ("main", "shift"):
                want = t[which]
                if not want and which == "shift":
                    continue
                group = "characters" if len(want) <= 1 else "words"
                tally[f"{which} {group}"][0] += matching.same_legend(r[which], want)
                tally[f"{which} {group}"][1] += 1
        out[path.stem[5:]] = {**{k: [round(v[0] / max(1, v[1]), 4), v[1]] for k, v in tally.items()},
                              "blank": [round(blank[0] / max(1, blank[1]), 4), blank[1]], "secondsPerKey": round(float(np.mean(seconds or [0])), 3)}
    print(json.dumps(out, indent=1, ensure_ascii=False))
    (Path(a.crops) / "scores.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    c = sub.add_parser("crops")
    c.add_argument("--out", required=True)
    r = sub.add_parser("read")
    r.add_argument("--crops", required=True)
    r.add_argument("--model", choices=sorted(MODELS), required=True)
    r.add_argument("--batch", type=int, default=16)
    r.add_argument("--height", type=int, help="each crop scaled to this height first (the answers go to read-<model>@<height>.jsonl)")
    r.add_argument("--list", default="truth.jsonl", help="the keys to read (board, key, crop) in the crops folder: truth.jsonl, or "
                   "pseudo-labels.py's disputes/keys.jsonl")
    s = sub.add_parser("score")
    s.add_argument("--crops", required=True)
    a = ap.parse_args()
    {"crops": crops, "read": read, "score": score}[a.step](a)


if __name__ == "__main__":
    main()
