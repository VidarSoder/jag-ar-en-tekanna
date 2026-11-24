# looks: the built models looked at beside their photos

The end-to-end number cannot see a case with teeth, a lost accent colour or keys turned at random. Since 2026-11-24
(the owner: "generate and make sure the 3d model works, more pictures to see if it looks good") the built model is
looked at beside its photo. Everything made here goes to `out/` (git-ignored); private boards' models stay there and
are reported only as "(private)".

| file | what |
|---|---|
| `build.py` | a folder of kept descriptions (score.py with `DESCRIPTIONS=<dir>`, check-photos.py `--descriptions <dir>`) built into `out/look-<id>.glb`, plus `-rect` and `-smooth` where mask_case logged its tries |
| `sheet.py` | the photo beside software renders of GLBs as one JPEG (no browser needed: a hidden browser pane draws no WebGL) |
| `compare.html` | the photo beside each built model in model-viewer, from one angle: `/looks/compare.html?id=<id>` on the keyboard-gold server (port 8771, serving `eval/`); `photos=` names another photo folder, `kinds=` the variants |

The way to look:

    # on the scoring machine: keep each board's auto description
    DESCRIPTIONS=looks/<name> ... score.py ...          # or: check-photos.py <photos> --free --descriptions looks/<name>
    # here: build, then render or open
    python3 keyboard-from-photo/eval/looks/build.py <descriptions folder>
    mug-from-photo/training/.venv/bin/python keyboard-from-photo/eval/looks/sheet.py <photo> out/<id>.jpg out/look-<id>.glb out/look-<id>-rect.glb
