"""The phone over Cycles' light (phone-camera.js, ported to torch) and the labels: takes each finished view
render.py left in <out>/work/ and writes photos/<id>.jpg, masks/<id>.png and a scenes.jsonl row as
make-synth.mjs does (look "cycles"): the case top's corners and, for key photos, every key's cap top in the
photo with how much of it shows and its width in pixels, and the camera's matrices. A background photo
goes in behind with the desk's shadows (Cycles' shadow catcher); Cycles' own light stands in for the
screen-space contact shadows. Runs beside render.py and stops when render.py is done and nothing is left.

    python keyboard-from-photo/training/synth/cycles/develop.py --out <folder> [--device cuda] [--once] [--render-pid <pid>]

--render-pid: also stop once that render.py process has gone (it crashed or was stopped) and nothing is left.
"""

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import draw  # noqa: E402

SCENERY = HERE.parents[1] / "data" / "scenery"
GREY = 128 / 255
ID_SIZE = 512
COC_MAX = 14                                             # phone-camera.js's 28 drawn pixels at 2x


def rnd(v, d=3):
    return round(float(v), d)


def warp(uv, extra, fx, aspect):
    """An output point (uv, y up) -> where the lens took it from (phone-camera.js's warp)."""
    h = 0.5 * math.sqrt(aspect * aspect + 1)
    q = (uv - 0.5) * torch.tensor([aspect, 1.0], device=uv.device) / h
    r2 = (q * q).sum(-1, keepdim=True)
    scale = 1 / max(1, 1 + fx["k1"] + fx["k2"])
    q = q * scale * (1 + fx["k1"] * r2 + fx["k2"] * r2 * r2) * (1 + extra * r2)
    return q * h / torch.tensor([aspect, 1.0], device=uv.device) + 0.5


def unwarp(u, v, fx, aspect):
    h, s = 0.5 * math.hypot(aspect, 1), 1 / max(1, 1 + fx["k1"] + fx["k2"])
    tx, ty = (u - 0.5) * aspect / h, (v - 0.5) / h
    qx, qy = tx, ty
    for _ in range(20):
        r2 = qx * qx + qy * qy
        f = s * (1 + fx["k1"] * r2 + fx["k2"] * r2 * r2)
        qx, qy = tx / f, ty / f
    return qx * h / aspect + 0.5, qy * h + 0.5


def sample(img, uv):
    """Bilinear lookup (clamped to the edge) of img (1, C, H, W, rows from the bottom as GL) at uv (H, W, 2)."""
    grid = (uv * 2 - 1).unsqueeze(0)
    return F.grid_sample(img, grid, mode="bilinear", padding_mode="border", align_corners=False)[0]


def gl(a, dev):
    """An image array (rows from the top) -> (1, C, H, W) with rows from the bottom, as GL textures are."""
    a = torch.as_tensor(np.ascontiguousarray(a), dtype=torch.float32, device=dev)
    if a.dim() == 2:
        a = a[..., None]
    return a.flip(0).permute(2, 0, 1)[None]


def aces(c):
    IN = torch.tensor([[0.59719, 0.35458, 0.04823], [0.07600, 0.90834, 0.01566], [0.02840, 0.13383, 0.83777]], device=c.device)
    OUT = torch.tensor([[1.60475, -0.53108, -0.07367], [-0.10208, 1.10813, -0.00605], [-0.00327, -0.07276, 1.07602]], device=c.device)
    c = torch.einsum("ij,jhw->ihw", IN, c / 0.6)
    c = (c * (c + 0.0245786) - 0.000090537) / (c * (0.983729 * c + 0.4329510) + 0.238081)
    return torch.einsum("ij,jhw->ihw", OUT, c).clamp(0, 1)


def srgb(c):
    return torch.where(c < 0.0031308, c * 12.92, 1.055 * c.clamp(min=1e-8) ** (1 / 2.4) - 0.055)


def expose(lin, fx):
    """Auto exposure (centre-weighted log average to mid grey) and white balance, on a 16 x 16 meter."""
    cells = F.adaptive_avg_pool2d(lin, 16)[0]            # (3, 16, 16), rows from the bottom
    j, i = torch.meshgrid(torch.arange(16, device=lin.device), torch.arange(16, device=lin.device), indexing="ij")
    w = torch.exp(-(((i + 0.5) / 16 - 0.5) ** 2 + ((j + 0.5) / 16 - 0.5) ** 2) / 0.12)
    lum = 0.2126 * cells[0] + 0.7152 * cells[1] + 0.0722 * cells[2]
    exposure = 0.22 * 2 ** fx["bias"] / math.exp(float((w * torch.log(lum + 1e-4)).sum() / w.sum()))
    mean = [float((w * cells[k]).sum()) for k in range(3)]
    grey = sum(mean) / 3
    gain = [min(1.4, max(0.7, (grey / max(m, 1e-6)) ** fx["awb"])) for m in mean]
    return exposure, [gain[0] * (1 + fx["warmth"]), gain[1] * (1 + fx["tint"]), gain[2] * (1 - fx["warmth"])]


def photograph(lin, depth, fx, W, H, size, dev):
    """phone-camera.js's optics, sensor and finish on the linear render (1, 3, H, W): the square photo (size, size, 3), uint8."""
    aspect = W / H
    g = torch.Generator(device=dev).manual_seed(int(fx["seed"]))
    ys, xs = torch.meshgrid(torch.arange(H, device=dev), torch.arange(W, device=dev), indexing="ij")
    uv = torch.stack([(xs + 0.5) / W, (ys + 0.5) / H], -1).float()
    texel = torch.tensor([1 / W, 1 / H], device=dev)
    exposure, balance = expose(lin, fx)

    def coc(at):
        d = sample(depth, at)[0].clamp(max=draw.FAR)
        return (fx["aperture"] * (1 - fx["focus"] / d.clamp(min=1e-4)).abs()).clamp(max=COC_MAX)
    gp, rp, bp = warp(uv, 0.0, fx, aspect), warp(uv, fx["fringe"], fx, aspect), warp(uv, -fx["fringe"], fx, aspect)
    c0 = coc(gp)
    motion = torch.tensor(fx["motion"], device=dev)
    blurred = c0.max() > 0.3 or float(motion.abs().max()) > 0.3
    a0 = torch.rand(H, W, generator=g, device=dev) * 2 * math.pi
    m0 = torch.rand(H, W, generator=g, device=dev)
    total = torch.zeros(H, W, device=dev)
    acc = torch.zeros(3, H, W, device=dev)
    for i in range(32 if blurred else 1):
        f = (i + 0.5) / 32
        ang = a0 + i * 2.3999632
        disc = torch.stack([torch.cos(ang), torch.sin(ang)], -1) * (math.sqrt(f) * c0)[..., None]
        off = (disc + motion * (torch.frac(m0 + i * 0.618034) - 0.5)[..., None]) * texel
        w = torch.ones(H, W, device=dev) if i == 0 else (coc(gp + off) - disc.norm(dim=-1) + 1).clamp(0, 1)
        acc += w * torch.stack([sample(lin[:, :1], rp + off)[0], sample(lin[:, 1:2], gp + off)[0], sample(lin[:, 2:], bp + off)[0]])
        total += w
    q = (uv - 0.5) * torch.tensor([aspect, 1.0], device=dev) / (0.5 * math.sqrt(aspect * aspect + 1))
    v = (1 - fx["vignette"] * (q * q).sum(-1)).clamp(min=0)
    c = acc / total * v * v

    # the sensor
    c = c * exposure * torch.tensor(balance, device=dev)[:, None, None]
    y = (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]).clamp(min=0)
    sigma = torch.sqrt(fx["shot"] * y + fx["read"])
    c = c + sigma * torch.randn(H, W, generator=g, device=dev)
    gh, gw = int(H / fx["blotch"]) + 3, int(W / fx["blotch"]) + 3
    lattice = torch.randn(2, gh, gw, generator=g, device=dev)
    p = torch.stack([xs / fx["blotch"], ys / fx["blotch"]], -1).float()
    i0, fr = p.floor().long(), p - p.floor()
    fr = fr * fr * (3 - 2 * fr)
    at = lambda dy, dx: lattice[:, i0[..., 1] + dy, i0[..., 0] + dx]   # noqa: E731
    blot = (at(0, 0) * (1 - fr[..., 0]) + at(0, 1) * fr[..., 0]) * (1 - fr[..., 1]) + (at(1, 0) * (1 - fr[..., 0]) + at(1, 1) * fr[..., 0]) * fr[..., 1]
    cb = blot * sigma * fx["chroma"]
    c = c + torch.stack([cb[0], -0.3 * (cb[0] + cb[1]), cb[1]])
    s = srgb(aces(c.clamp(min=0)))
    l = 0.2126 * s[0] + 0.7152 * s[1] + 0.0722 * s[2]
    s = l + (s - l) * fx["saturation"]
    s = ((s - 0.5) * fx["contrast"] + 0.5).clamp(0, 1)

    # sharpening and the letterbox
    k = torch.tensor([[0.0625, 0.125, 0.0625], [0.125, 0.25, 0.125], [0.0625, 0.125, 0.0625]], device=dev)
    blur = F.conv2d(F.pad(s[:, None], (1, 1, 1, 1), mode="replicate"), k[None, None])[:, 0]
    s = (s + fx["sharpen"] * (s - blur)).clamp(0, 1)
    ox, oy = (size - W) // 2, (size - H) // 2
    out = torch.full((3, size, size), GREY, device=dev)
    out[:, oy:oy + H, ox:ox + W] = s.flip(1)            # rows from the top again
    return (out.permute(1, 2, 0) * 255 + 0.5).clamp(0, 255).byte().cpu().numpy(), exposure, balance, (ox, oy)


def mask_through_lens(keyboard, fx, W, H, size, dev):
    """The keyboard's pixels through the same lens, in the letterbox (black round it)."""
    ys, xs = torch.meshgrid(torch.arange(H, device=dev), torch.arange(W, device=dev), indexing="ij")
    uv = torch.stack([(xs + 0.5) / W, (ys + 0.5) / H], -1).float()
    m = (sample(gl(keyboard.astype(np.float32), dev), warp(uv, 0.0, fx, W / H))[0] >= 0.5).flip(0)
    out = np.zeros((size, size), np.uint8)
    ox, oy = (size - W) // 2, (size - H) // 2
    out[oy:oy + H, ox:ox + W] = m.cpu().numpy() * 255
    return out


def seen_keys(tops, model, view, proj, occluder, fx, W, H, size, frame):
    """make-synth's ID pass, in numpy: the cap tops (lifted half a millimetre) drawn together with a depth
    test among themselves, at most ID_SIZE pixels on the long side, where nothing that can stand in front
    of the board (a mug, the cable, a hand: Cycles' object index 2) covers them. seen: the pixels a key
    keeps over its whole projected area; px: its top's width in the photo."""
    if not tops:
        return []
    iw, ih = (ID_SIZE, round(ID_SIZE * H / W)) if W >= H else (round(ID_SIZE * W / H), ID_SIZE)
    rows = (np.arange(ih) + 0.5) * H / ih
    cols = (np.arange(iw) + 0.5) * W / iw
    hidden = occluder[np.minimum(rows.astype(int), H - 1)][:, np.minimum(cols.astype(int), W - 1)][::-1]   # rows from the bottom
    zbuf, ids = np.full((ih, iw), np.inf), np.full((ih, iw), -1)
    drawn_all = []
    for i, c in tops:
        lifted = np.array(c, float) + [0, 0.0005, 0]
        ndc = draw.project(lifted, model, view, proj)
        drawn_all.append((i, draw.project(np.array(c, float), model, view, proj)))
        px = (ndc[:, 0] + 1) / 2 * iw, (ndc[:, 1] + 1) / 2 * ih
        for tri in ((0, 1, 2), (0, 2, 3)):
            x, y, z = px[0][list(tri)], px[1][list(tri)], ndc[list(tri), 2]
            x0, x1 = max(0, int(np.floor(x.min()))), min(iw - 1, int(np.ceil(x.max())))
            y0, y1 = max(0, int(np.floor(y.min()))), min(ih - 1, int(np.ceil(y.max())))
            if x0 > x1 or y0 > y1:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            den = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
            if abs(den) < 1e-12:
                continue
            l0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / den
            l1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / den
            l2 = 1 - l0 - l1
            inside = (l0 >= 0) & (l1 >= 0) & (l2 >= 0)
            depth = l0 * z[0] + l1 * z[1] + l2 * z[2]
            zb, ib = zbuf[y0:y1 + 1, x0:x1 + 1], ids[y0:y1 + 1, x0:x1 + 1]
            nearer = inside & (depth <= zb) & (depth >= -1) & (depth <= 1)
            zb[nearer], ib[nearer] = depth[nearer], i
    ids[hidden] = -1
    counts = np.bincount(ids[ids >= 0].ravel(), minlength=max(i for i, _ in tops) + 1)
    out = []
    for i, d in drawn_all:
        area = sum((d[j, 0] * d[(j + 1) % 4, 1] - d[(j + 1) % 4, 0] * d[j, 1]) * (iw / 2) * (ih / 2) for j in range(4))
        top = []
        for p in d:
            u, v = unwarp(0.5 + 0.5 * p[0], 0.5 + 0.5 * p[1], fx, W / H)
            top.append([rnd((frame[0] + u * W) / size, 5), rnd((frame[1] + (1 - v) * H) / size, 5)])
        out.append({"i": i, "top": top, "seen": rnd(min(1, counts[i] / max(1, abs(area / 2)))),
                    "px": rnd(math.hypot(top[1][0] - top[0][0], top[1][1] - top[0][1]) * size, 1)})
    return out


def develop(job, npz, out, dev):
    p, board = job["plan"], job["board"]
    k, fx, size = p["camera"], p["fx"], p["size"]
    W, H = k["W"], k["H"]
    t0 = time.time()
    a = np.load(npz)
    rgb = a["rgb"].astype(np.float32)
    if p["desk"]["kind"] == "photo":                      # the background photo behind, with the desk's shadows on it
        bg = np.asarray(Image.open(SCENERY / "backgrounds" / p["desk"]["photo"]).convert("RGB").resize((W, H), Image.BILINEAR), np.float32) / 255
        bg = np.where(bg < 0.04045, bg / 12.92, ((bg + 0.055) / 1.055) ** 2.4)
        alpha = a["alpha"].astype(np.float32)[..., None]
        rgb = rgb + (1 - alpha) * bg * a["catcher"].astype(np.float32)[..., None]
    lin = gl(rgb, dev)
    depth = gl(np.where(a["depth"] > 1e5, draw.FAR, a["depth"]), dev)
    photo, exposure, balance, (ox, oy) = photograph(lin, depth, fx, W, H, size, dev)
    mask = mask_through_lens(a["index"] == 1, fx, W, H, size, dev)
    Image.fromarray(photo).save(out / "photos" / f"{p['id']}.jpg", quality=round(fx["quality"] * 100))
    Image.fromarray(mask).save(out / "masks" / f"{p['id']}.png")

    model, view, proj = np.array(p["model"]), np.array(k["view"]), np.array(k["projection"])
    corners = []
    for q in draw.project(board["cornersGl"], model, view, proj):
        u, v = unwarp(0.5 + 0.5 * q[0], 0.5 + 0.5 * q[1], fx, W / H)
        corners.append([rnd((ox + u * W) / size, 5), rnd((oy + (1 - v) * H) / size, 5)])
    keys = p["purpose"] == "keys"
    row = {"id": p["id"], "seed": p["seed"], "view": p["view"], "labels": board["labels"], "look": "cycles",
           "area": rnd((mask > 0).mean(), 6), "corners": corners,
           "camera": {"fov": rnd(k["fov"], 2), "elevationDeg": rnd(math.degrees(k["elevation"]), 1), "azimuthDeg": rnd(math.degrees(k["azimuth"]), 1),
                      "yawDeg": rnd(math.degrees(p["yaw"]), 1), "aspect": rnd(k["aspect"]), "fill": rnd(k["fill"]), "cropped": k["cropped"]},
           "ground": p["desk"]["kind"], "cable": bool(p["cable"]), "things": len(p["things"]), "quality": rnd(fx["quality"], 2),
           "surface": {"caps": p["surface"]["caps"], "capRough": rnd(p["surface"]["capRough"], 2), "caseRough": rnd(p["surface"]["caseRough"], 2)}}
    if keys:
        col = lambda m: [rnd(v, 6) for v in np.asarray(m).T.ravel()]   # noqa: E731 - three.js's column-major elements
        row.update(purpose="keys", keys=seen_keys(board["keyTops"], model, view, proj, a["index"] == 2, fx, W, H, size, (ox, oy)),
                   frame=[ox, oy, W, H], matrices={"model": col(model), "view": col(view), "projection": col(proj), "k": [rnd(fx["k1"], 5), rnd(fx["k2"], 5)]})
    row["effects"] = {"k1": rnd(fx["k1"], 4), "fringe": rnd(fx["fringe"], 4), "vignette": rnd(fx["vignette"]), "aperturePx": rnd(fx["aperture"], 2),
                      "motionPx": rnd(math.hypot(*fx["motion"]), 2), "iso": round(fx["iso"]), "denoise": rnd(fx["denoise"], 2), "sharpen": rnd(fx["sharpen"], 2),
                      "exposure": rnd(exposure), "evBias": rnd(fx["bias"], 2), "balance": [rnd(b) for b in balance], "contrast": rnd(fx["contrast"]),
                      "saturation": rnd(fx["saturation"])}
    row["render"] = {**p["render"], "times": {**p["times"], "develop": round(time.time() - t0, 3)}, "cameraCheckPx": p["cameraCheckPx"]}
    with open(out / "scenes.jsonl", "a") as f:
        f.write(json.dumps(row) + "\n")


def running(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--once", action="store_true", help="develop what is there and stop")
    ap.add_argument("--render-pid", type=int, help="stop when this render.py process has gone and nothing is left")
    a = ap.parse_args()
    work = a.out / "work"
    for d in ("photos", "masks"):
        (a.out / d).mkdir(parents=True, exist_ok=True)
    made = 0
    while True:
        jobs = sorted(work.glob("*.json"))
        for job in jobs:
            npz = job.with_suffix(".npz")
            try:
                develop(json.loads(job.read_text()), npz, a.out, a.device)
                made += 1
            except Exception as err:                       # noqa: BLE001 - a view that fails is said and left out
                print(f"{job.stem} failed: {type(err).__name__}: {err}", flush=True)
                job.rename(job.with_suffix(".failed"))
                continue
            job.unlink()
            npz.unlink()
        if not jobs:
            if a.once or (work / "render.done").exists() or (a.render_pid and not running(a.render_pid)):
                break
            time.sleep(1)
    print(f"{made} photos developed into {a.out}")


if __name__ == "__main__":
    main()
