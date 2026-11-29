"""Export pass 2's two networks for the browser, for the legends' language (app/src/reading/letters.js): the aligner
(cap-top centres on the straightened board) and the key reader's main legend (the key reader's body and its main
head only), in the reader's layer format (training/reader/export-js.py: batch norm folded into the convolutions, the
weights as float16), so the page's own engine runs them (reader-net.js in JavaScript, reader-gpu.js on WebGPU).

The aligner's top-down path (each scale's 1x1 lateral, the coarser one resized and added) is written as the engine's
"resize and concatenate, then a 1x1 convolution": the convolution's weights are the identity over the resized
channels beside the lateral's own, so it adds the two.

Also writes the checks: a fixed input and PyTorch's outputs for each network (tests/fixtures/pass-two-reference.json),
and pass 2 traced on some public gold photos from r7-t15's own readings (tests/fixtures/pass-two-gold.json: the
corners, the case, the layout's keys, the aligner's marks, the fit, the letter keys' boxes and reads, the language
the letters name), for checking the page's pass 2 against Python's in a browser (Node decodes no JPEG).

    <venv>/bin/python keyboard-from-photo/training/keys/export-js.py <runs folder> [--out <folder>]

The runs folder holds a1 and k7 (the e2e tree's on the Studio); run from the repo root, with node on PATH (the
builder). Writes app/models/pass-two/{aligner,keys}.{json,bin} and the two fixtures, or all of them into --out.
"""

import base64
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import torch

# from the repo root as a file, or piped to the training machine through ssh (python - ... < export-js.py)
HERE = Path(__file__).resolve().parent if sys.argv[0] != "-" else Path.cwd() / "keyboard-from-photo" / "training" / "keys"
PART = HERE.parents[1]
sys.path.insert(0, str(PART / "eval" / "end-to-end"))
import chain  # noqa: E402
from aligner import STRIDE  # noqa: E402

spec = importlib.util.spec_from_file_location("reader_export", PART / "training" / "reader" / "export-js.py")
reader_export = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(PART / "training" / "reader"))
spec.loader.exec_module(reader_export)
Writer, conv_bn, linear, repvit_stage = reader_export.Writer, reader_export.conv_bn, reader_export.linear, reader_export.repvit_stage

RUNS = Path(sys.argv[1]).expanduser()
OUT = PART / "app" / "models" / "pass-two"
FIXTURES = PART / "tests" / "fixtures"
if "--out" in sys.argv:
    OUT = FIXTURES = Path(sys.argv[sys.argv.index("--out") + 1])
ALIGNER, KEYS, READER = "a1", "k7", "r7-t15"
if "--keys-run" in sys.argv:
    KEYS = sys.argv[sys.argv.index("--keys-run") + 1]
# Public gold photos r7 reads as ISO: letters that fix r7 (the Raspberry Pi, the Hama, the Ornata), that agree with
# it (the Cherry, the Swedish Apple), the one they break (the Microsoft), and one where they name nothing (the K835).
GOLD_PHOTOS = ["raspberry-pi-keyboard-norwegian", "hama-sl570-6215", "razer-ornata-chroma-top", "cherry-g80-german",
               "apple-wireless-keyboard-swedish", "microsoft-wired-keyboard-200-5454", "logitech-k835-norwegian"]
# Where Å Ä Ö Ø Æ Ü and ß are on ISO layouts: the keys right of P, L and 0 in their rows (2, 3, 1 of them). Pass 2's
# letters on these alone name the same language as on every key (2026-11-28, gold and the new photos).
LETTER_KEYS = (("P", 2), ("L", 3), ("0", 1))


def repvit_body(body, w):
    """A timm RepViT's stem and stages as the page's stages: s4 (from the input: the stem and the first stage), s8,
    s16 and, when the body has it, s32."""
    stem = body.stem
    s4 = [{"residual": False, "layers": [conv_bn(stem.conv1.fuse(), None, "gelu", w), conv_bn(stem.conv2.fuse(), None, None, w)]}]
    stages = list(body.stages) if hasattr(body, "stages") else [m for name, m in body.named_children() if name.startswith("stages")]
    out = {"s4": {"from": "input", "blocks": s4 + repvit_stage(stages[0], w)}}
    for name, st in zip(("s8", "s16", "s32"), stages[1:]):
        out[name] = repvit_stage(st, w)
    return out


def plain_conv(conv, w, act=None, bn=None):
    return conv_bn(conv, bn, act, w)


def adding(lateral, width, w):
    """lateral(f) + resized coarser (width channels), as one 1x1 convolution over [resized, f]."""
    weight = lateral.weight.detach().double()
    eye = torch.eye(width, dtype=torch.float64).view(width, width, 1, 1)
    both = torch.cat([eye, weight], 1)
    return {"op": "conv", "k": 1, "stride": 1, "pad": 0, "groups": 1, "cin": both.shape[1], "cout": width, "act": None,
            "w": w.add(both.numpy()), "b": w.add(lateral.bias.detach().double().numpy())}


def export_aligner(net, w):
    width = net.lateral[0].out_channels
    return {"format": "pass-two/1", "kind": "aligner", "run": ALIGNER, "dtype": "float16",
            "mean": net.mean.view(-1).tolist(), "std": net.std.view(-1).tolist(),
            "canvas": list(chain.PAD), "stride": STRIDE,
            "encoder": repvit_body(net.body, w),
            "lateral16": plain_conv(net.lateral[2], w), "add8": adding(net.lateral[1], width, w), "add4": adding(net.lateral[0], width, w),
            "head": [plain_conv(net.head[0], w, "relu", net.head[1]), plain_conv(net.head[3], w)]}


def export_keys(net, w):
    return {"format": "pass-two/1", "kind": "keys", "run": KEYS, "dtype": "float16",
            "mean": net.mean.view(-1).tolist(), "std": net.std.view(-1).tolist(), "crop": 96,
            "encoder": repvit_body(net.body, w), "main": linear(net.legends["main"], w),
            "colours": [linear(net.colours[0], w), linear(net.colours[2], w)],
            "state": linear(net.classes["state"], w),
            "marks": linear(net.marks, w),
            "worn": linear(net.classes["worn"], w),
            "kindHead": linear(net.classes["kind"], w),
            "legend": chain.KEY_VOCAB["legend"],
            "stateNames": chain.KEY_VOCAB["state"],
            "marksNames": chain.KEY_VOCAB["marks"],
            "kindNames": chain.KEY_VOCAB["kind"]}


def write(name, graph, w):
    (OUT / f"{name}.json").write_text(json.dumps(graph, ensure_ascii=False, separators=(",", ":")))
    np.concatenate(w.chunks).astype("<f2").tofile(OUT / f"{name}.bin")
    print(f"{OUT / name}.bin: {(OUT / f'{name}.bin').stat().st_size / 1e6:.2f} MB")


def letter_keys(keys):
    """The placed keys right of P, L and 0 (LETTER_KEYS), as letters.js picks them."""
    out = []
    for name, n in LETTER_KEYS:
        at = [k for k in keys if k["layoutMain"].upper() == name and not k.get("r")]
        if not at:
            continue
        x0, y0 = at[0]["u"][0], at[0]["u"][1]
        row = sorted((k for k in keys if not k.get("r") and k["state"] != "empty" and abs(k["u"][1] - y0) < 0.25 and k["u"][0] > x0),
                     key=lambda k: k["u"][0])
        out += row[:n]
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    chain.RUNS = RUNS
    readers = chain.Readers(READER, aligner=ALIGNER, keys=KEYS, load_reader=False)
    aligner, keys = readers.aligner, readers.keys
    wa, wk = Writer(), Writer()
    write("aligner", export_aligner(aligner, wa), wa)
    write("keys", export_keys(keys, wk), wk)

    b64 = lambda t: base64.b64encode(np.asarray(t, "<f4").tobytes()).decode()
    xa = torch.rand(1, 3, 96, 128, generator=torch.Generator().manual_seed(1))
    xk = torch.rand(1, 3, 96, 96, generator=torch.Generator().manual_seed(2))
    with torch.no_grad():
        heat = aligner(xa)[0, 0]
        main_logits = keys(xk)["legends"]["main"][0]
    (FIXTURES / "pass-two-reference.json").write_text(json.dumps({
        "aligner": {"run": ALIGNER, "shape": [3, 96, 128], "input": b64(xa), "heat": b64(heat), "heatShape": list(heat.shape)},
        "keys": {"run": KEYS, "shape": [3, 96, 96], "input": b64(xk), "main": b64(main_logits)}}))

    # Pass 2 traced from r7's readings: the first lay (chain.lay), as run() records lettersSay.
    from builder import Builder
    from PIL import Image
    seen = {}
    real_peaks, real_fit = chain.peaks, chain.fit
    chain.peaks = lambda heat, threshold=0.3: seen.__setitem__("marks", real_peaks(heat, threshold)) or seen["marks"]
    chain.fit = lambda marks, u, px_per_mm, tolerance=0.3: seen.__setitem__("fit", real_fit(marks, u, px_per_mm, tolerance)) or seen["fit"]
    scores = {p["id"]: p for p in json.loads((PART / "training" / "runs" / READER / "gold-scores.json").read_text())["photos"]}
    rows = []
    with Builder() as builder:
        for name in GOLD_PHOTOS:
            p = scores[name]
            photo = Image.open(PART / "eval" / "gold" / "photos" / f"{name}.jpg").convert("RGB")
            corners_px = np.asarray(p["corners"], float) * photo.size
            kb = chain.described(builder, p["read"], p["colours"], READER)
            laid = chain.lay(photo, readers, builder, kb, corners_px, False, True)
            placed = [k for k in laid["keys"] if k["state"] != "empty"]
            g, share = seen["fit"]
            letters = letter_keys(laid["keys"])
            rows.append({
                "photo": f"eval/gold/photos/{name}.jpg", "size": list(photo.size), "corners": p["corners"], "picked": p["read"],
                "description": kb, "case": [round(v, 3) for v in laid["case"][:2]],
                "keys": [{"index": k["index"], "u": k["u"], "centreU": [round(v, 4) for v in k["centreU"]], "r": k["r"],
                          "layoutMain": k["layoutMain"], "state": k["state"]} for k in laid["keys"]],
                "marks": np.round(seen["marks"][0], 1).tolist(), "fit": None if g is None else np.asarray(g).tolist(), "share": share,
                "letters": [{"index": k["index"], "layoutMain": k["layoutMain"], "fitQuad": k.get("fitQuad"),
                             "main": (k.get("read") or {}).get("main")} for k in letters],
                "lettersSay": chain.language_from_letters(letters), "placed": len(placed)})
            print(name, rows[-1]["lettersSay"], [(k["layoutMain"], k["main"]) for k in rows[-1]["letters"]])
    (FIXTURES / "pass-two-gold.json").write_text(json.dumps({"reader": READER, "aligner": ALIGNER, "keys": KEYS,
                                                           "letterKeys": LETTER_KEYS, "photos": rows}, ensure_ascii=False, indent=0) + "\n")


if __name__ == "__main__":
    main()
