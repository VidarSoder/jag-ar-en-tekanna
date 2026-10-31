"""The network the shipped cut-out model starts from, as its maker describes it, and how much of it
we keep: an ImageNet photo classifier (1000 classes), against the cut-out model built on its first
stages (model.py). The shipped model's own run says which (app/models/cutout/model.json, its run's
metrics.json): MobileNetV3-Small from torchvision, or RepViT-M0.9 from timm. For the "Hur funkar
det" page. -> backbone.json

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/describe-backbone.py
"""

import json
from pathlib import Path

from model import INPUT, CutoutNet

HERE = Path(__file__).resolve().parent
run = json.loads((HERE.parent / "app" / "models" / "cutout" / "model.json").read_text())["run"]
backbone = json.loads((HERE / "runs" / run / "metrics.json").read_text())["args"].get("backbone") or "mnv3s"
count = lambda m: sum(p.numel() for p in m.parameters())  # noqa: E731

if backbone == "repvit_m0_9":
    import timm
    from huggingface_hub import hf_hub_download
    from timm.utils.model import reparameterize_model
    full = timm.create_model("repvit_m0_9.dist_450e_in1k", pretrained=False)
    cfg = full.pretrained_cfg
    # its weights file as published (training-time branches and a distillation head included)
    file = Path(hf_hub_download(cfg["hf_hub_id"], "model.safetensors"))
    ours = reparameterize_model(CutoutNet(pretrained=False, backbone=backbone, parts=3))
    encoder = count(ours.taps)
    original = {
        "parameters": count(reparameterize_model(full)), "fileMB": round(file.stat().st_size / 1e6, 3), "classes": cfg["num_classes"],
        "input": cfg["input_size"][-1], "stages": len(full.stages),
    }
    out = {"name": "RepViT-M0.9", "weights": "dist_450e_in1k", "licence": cfg["license"], "recipe": "https://github.com/THU-MIG/RepViT",
           "original": original,
           "cutout": {"parameters": count(ours), "encoderParameters": encoder, "decoderParameters": count(ours) - encoder,
                      "stagesKept": 3, "input": INPUT, "outputs": "one value per pixel each: mug, handle, opening"}}
else:
    from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small
    meta = MobileNet_V3_Small_Weights.IMAGENET1K_V1.meta
    full = mobilenet_v3_small()
    ours = CutoutNet(pretrained=False)
    encoder = sum(count(part) for part in (ours.s2, ours.s4, ours.s8, ours.s16))
    out = {
        "name": "MobileNetV3-Small",
        "weights": "IMAGENET1K_V1",
        "licence": "bsd-3-clause",
        "recipe": meta["recipe"],
        "original": {
            "parameters": meta["num_params"], "fileMB": meta["_file_size"], "gflops": meta["_ops"], "classes": len(meta["categories"]),
            "input": 224, "imagenetTop1": meta["_metrics"]["ImageNet-1K"]["acc@1"], "stages": len(full.features),
        },
        "cutout": {
            "parameters": count(ours), "encoderParameters": encoder, "decoderParameters": count(ours) - encoder,
            "stagesKept": 9, "input": INPUT, "outputs": "one value per pixel: mug or not",
        },
    }
(HERE / "backbone.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
