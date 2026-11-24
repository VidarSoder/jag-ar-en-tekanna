"""Accent caps from the key reader's per-key colours (2026-11-24). Looked at beside their photos, boards lost their
accent caps (corne's cyan, gmmk-pro's honey, keychron-q6's teal and yellow): the chain builds every cap in the board's
alpha or modifier colour, though the key reader reads each key's cap. As read, per key, its colour is darker than the
cap (shading) and thrown by bright legends (readCapColourErr 0.113 vs the board colourway's 0.086), so it is written in
only where it plainly is another colour: a key whose read colour is coloured (CHROMA) and far from the board's usual
read (FAR) and in hue, not only in light (HUE: shading darkens a yellow cap, it does not make it another colour), with at least one other such key near its colour (a group, not one misread), and all of them no more than
MAX_SHARE of the board (else it is the board's own colour). Each group's colour is its median read, moved by how far
the board's usual read sits from the colourway's alpha cap (the shading's offset).
"""

import numpy as np

CHROMA = 0.15      # max - min channel (0-1) of the read colour: coloured, not grey
FAR = 0.15         # mean absolute channel difference from the board's median read
HUE = 0.06         # mean absolute difference of the chromaticity (each channel over their sum) from the median read
NEAR = 0.10        # two candidates this close are one colour
MIN_KEYS = 8       # reads needed to know the board's usual colour
MAX_SHARE = 0.4    # accents are at most this share of the read keys


def rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float) / 255


def hexof(c):
    return "#" + "".join(f"{int(round(float(v) * 255)):02x}" for v in np.clip(c, 0, 1))


def accents(reads, alpha_cap):
    """reads: {key index: read cap hex}; alpha_cap: the colourway's alpha cap hex. Returns {key index: cap hex} for the
    keys taken as accents (empty when none)."""
    if len(reads) < MIN_KEYS or not alpha_cap:
        return {}
    idx = list(reads)
    c = np.array([rgb(reads[i]) for i in idx])
    base = np.median(c, axis=0)
    far = np.abs(c - base).mean(1) >= FAR
    chroma = lambda x: x / np.maximum(x.sum(-1, keepdims=True), 1e-6)   # noqa: E731
    far &= np.abs(chroma(c) - chroma(base)).mean(1) >= HUE
    coloured = (c.max(1) - c.min(1)) >= CHROMA
    cand = [n for n in range(len(idx)) if far[n] and coloured[n]]
    groups, left = [], set(cand)
    while left:                                           # each candidate with every candidate near it, grown
        seed = left.pop()
        group, grew = {seed}, True
        while grew:
            grew = False
            for n in list(left):
                if min(np.abs(c[n] - c[g]).mean() for g in group) < NEAR:
                    group.add(n)
                    left.discard(n)
                    grew = True
        if len(group) >= 2:
            groups.append(sorted(group))
    if sum(map(len, groups)) > MAX_SHARE * len(idx):
        return {}
    shift = rgb(alpha_cap) - base
    out = {}
    for g in groups:
        colour = hexof(np.median(c[g], axis=0) + shift)
        out.update({idx[n]: colour for n in g})
    return out
