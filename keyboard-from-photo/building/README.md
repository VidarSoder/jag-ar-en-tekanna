# building

How everything outside the page calls the keyboard builder. There is one builder, in JavaScript:
[`app/src/building/`](../app/src/building/) (a keyboard/1 description in, the animated 3D keyboard
out). The page runs it in the browser; the references, the examples, the standard keyboard, the
synthetic photos, reading a photo and the tests run it in Node through this folder. Python keeps
what is Python's: measuring a board off its photo, fitting the camera, training and scoring the
reader.

| File | What it is |
|---|---|
| `cli.mjs` | The builder from the command line: one Node process takes any number of jobs (JSON lines on stdin, one answer per line on stdout): `build` (GLB, on the desk or alone or static; the triangles and atlas for a caller that draws them; the parts), `ref` (the builder's input, no build), `expand`, `merge` (a GLB onto the desk), `describe` (a reading as keyboard/1, the page's own `describe()`), `keyColours`. Every option is in its header. |
| `builder.py` | The Python client: `Builder()` keeps one `cli.mjs` process open; `build()`, `ref()`, `expand()`, `describe()`, `merge()`; a photo goes in as a Pillow image (its pixels, so the builder sees what Pillow decodes), a camera as `viewing/camera.py`'s JSON. `Builder.pool(n)` runs n processes side by side. |

    sys.path.insert(0, str(PART / "building"))
    from builder import Builder
    with Builder() as b:
        glb = b.build(description, desk=True).glb

It reads the tables from `description/` (keycap profiles, mechanisms, the layout library), the
fonts from `app/src/building/data/fonts/`, the desk from `app/scene/setting.glb` and the reader's
names from `training/reader/vocab.json`. A build takes about half a second (the legend atlas, 4096
px, is most of it); the synthetic photos run one process per job.
