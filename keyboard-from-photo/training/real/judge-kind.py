"""What each real photo shows, by an image-text model, so check-real.py keeps only photos of one whole
computer keyboard: the mask measures say how clean the outline is, not what the outlined thing is
(a review sheet of "good" photos on 2026-10-31 held a hole punch, a piano, a keyboard's underside
with its label, a single keycap, two stacked boards).

The judge is SigLIP so400m (google/siglip-so400m-patch14-384, Apache-2.0), offline, zero-shot: each
photo against the descriptions in KINDS; its logits, softmaxed over the kinds, give how sure it is
of each. Every kind is a specific thing: catch-alls ("a keyboard in its box", "some other object")
took most straight-on product shots of fine keyboards on a first try, so there are none; the
whole machines the mask teachers outline as one object (a computer with its monitor, a server, a
terminal, a typewriter, a desk of them) each have a kind of their own, so a home computer counts
only when it is the keyboard-shaped kind. A photo counts as a keyboard when the keyboard kinds together hold at least
KEYBOARD (home computers such as a Commodore 64 or an ABC 80 count, as in gold).

Writes training/data/real/kind.jsonl: id, keyboard (0-1), the most likely kind, every kind's logit
(so a decision can be weighed again without judging again).
A rerun carries on where it stopped.

    HF_HOME=/Volumes/SSD/seetangent/hf PYTHONPATH=<a folder with sentencepiece> \
      mug-from-photo/training/.venv/bin/python keyboard-from-photo/training/real/judge-kind.py
"""

import json
import os
import sys
import time
from pathlib import Path

import torch
from PIL import Image

HERE = Path(__file__).resolve().parent
REAL = Path(os.environ["KB_REAL"]) if os.environ.get("KB_REAL") else HERE.parents[1] / "training" / "data" / "real"   # KB_REAL: another folder of photos (real-photos-odd)
MODEL = "google/siglip-so400m-patch14-384"
KINDS = {                                                    # kind -> description; the first three are keyboards
    "keyboard": "a photo of a computer keyboard",
    "mechanical": "a photo of a mechanical keyboard with keycaps",
    "home-computer": "a photo of a vintage home computer with a built-in keyboard",
    "laptop": "a photo of a laptop or a tablet",
    "piano": "a photo of a piano keyboard, a synthesizer or a MIDI controller",
    "keycap": "a close-up photo of a single keycap",
    "switch": "a close-up photo of a keyboard switch",
    "underside": "a photo of the underside of a keyboard with a label",
    "label": "a photo of a label, a sticker or a card",
    "several": "a photo of several keyboards",
    "monitor": "a photo of a computer monitor or a computer terminal with a screen",
    "computer": "a photo of a desktop computer case or a server",
    "typewriter": "a photo of a typewriter",
    "desk": "a photo of a desk with several computers",
    "keypad": "a photo of a numeric keypad or a calculator",
    "panel": "a photo of a control panel or a box with buttons and switches",
}
KEYBOARDS = ("keyboard", "mechanical", "home-computer")
KEYBOARD = 0.6


def features(out):
    """The embedding, normalised: a tensor, or (newer transformers) an output holding it."""
    out = out if torch.is_tensor(out) else out.pooler_output
    return out / out.norm(dim=-1, keepdim=True)


def main():
    from transformers import AutoModel, AutoProcessor
    out = REAL / "kind.jsonl"
    done = {json.loads(line)["id"] for line in out.open()} if out.exists() else set()
    names = [p.stem for p in sorted((REAL / "photos").glob("*.jpg")) if p.stem not in done]
    if "--ids" in sys.argv:                                  # only these first (a JSON list of ids), the rest on a later run
        wanted = set(json.loads(Path(sys.argv[sys.argv.index("--ids") + 1]).read_text()))
        names = [n for n in names if n in wanted]
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    model = AutoModel.from_pretrained(MODEL, torch_dtype=torch.float16).to(device).eval()
    processor = AutoProcessor.from_pretrained(MODEL)
    text = processor(text=list(KINDS.values()), padding="max_length", return_tensors="pt").to(device)
    with torch.no_grad():
        t = features(model.get_text_features(**text))
    started = time.time()
    with out.open("a") as f:
        for i in range(0, len(names), 16):
            batch = names[i:i + 16]
            images = [Image.open(REAL / "photos" / f"{n}.jpg").convert("RGB") for n in batch]
            pixels = processor(images=images, return_tensors="pt")["pixel_values"].to(device, torch.float16)
            with torch.no_grad():
                v = features(model.get_image_features(pixel_values=pixels))
                logits = (v @ t.T) * model.logit_scale.exp() + model.logit_bias
                logits = logits.float().cpu()
            for name, row in zip(batch, logits):
                share = dict(zip(KINDS, row.softmax(-1).tolist()))
                f.write(json.dumps({"id": name, "keyboard": round(sum(share[k] for k in KEYBOARDS), 4), "kind": max(share, key=share.get),
                                    "logits": dict(zip(KINDS, (round(float(x), 3) for x in row)))}) + "\n")
            f.flush()
            if (i // 16) % 25 == 0:
                print(f"{i + len(batch)} of {len(names)}, {(time.time() - started) / (i + len(batch)):.2f} s each", flush=True)
    print(len(names), "judged into", out, flush=True)


if __name__ == "__main__":
    sys.exit(main())
