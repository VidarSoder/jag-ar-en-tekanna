# Licences of what SeeKopp uses

The code itself is MIT ([LICENSE](LICENSE)); what MIT does not cover is said in the main
[README](../README.md#licens).

SeeKopp is free and earns nothing, so it is non-commercial use. Material under licences that
allow only non-commercial use may therefore be used too. Everything is credited here. Each
photo's own author, licence and source sit in the manifests listed below.

## Shipped with the page

| What | Licence | Where |
|---|---|---|
| Instrument Serif (typeface) | SIL Open Font License 1.1 | `web-shell/site/fonts/` (shared, served as `shell/fonts/`), https://github.com/Instrument/instrument-serif |
| manifold-3d 3.5.4 (the solid for 3MF/STL) | Apache 2.0 | `app/vendor/manifold-3d@3.5.4/LICENSE`, https://github.com/elalish/manifold |
| The cut-out model (Koppsax) | ours; its backbone is RepViT-M0.9 (Wang et al. 2024, [THU-MIG/RepViT](https://github.com/THU-MIG/RepViT)) with ImageNet weights from timm, `repvit_m0_9.dist_450e_in1k` (Apache 2.0) | `app/models/cutout/` |
| The reading model (Koppkik) | ours; its backbone is RepViT-M0.9 too, with the same ImageNet weights from timm (Apache 2.0) | `app/models/reading/` |
| Example photos | per photo (public domain, CC BY-SA, one the owner's own) | `app/examples/manifest.json`, credited on the licence page (`app/licenser.html`) |
| The 3D view's room and table: Poly Haven "Warm Restaurant (Night)" panorama and "Wood Table 001" texture, blurred and resized by `publishing/make-scene.py` | CC0 | `app/scene/`, https://polyhaven.com/a/warm_restaurant_night, https://polyhaven.com/a/wood_table_001 |

## In the repository only (not shipped)

| What | Licence | Where |
|---|---|---|
| Moomin illustration on a cup in an early render | © Moomin Characters | `docs/muminmamma.png` |

## Used for training and measuring (not shipped)

| What | Licence | Where |
|---|---|---|
| Wikimedia Commons photos | CC0, public domain, CC BY, CC BY-SA, per photo (credited there) | `training/real-manifest.json`, `eval/gold/gold.json` (main and wide sets); for the reading model's cup check `training/commons-cups-manifest.json` (cups) and `training/not-cups-manifest.json` (teapots, jugs, vases and the like, `provider: wikimedia`) |
| Openverse photos | per photo | `training/openverse-manifest.json` |
| LVIS masks on COCO photos | masks CC BY 4.0; photos per Flickr licence | `training/collect-lvis.py`, `training/real-manifest.json`; the not-a-cup crops in `training/not-cups-manifest.json` (no provider) |
| More COCO and Open Images photos, masks drawn by SAM 3 and BiRefNet-lite | photos per Flickr licence, some non-commercial only (CC BY-NC, CC BY-NC-SA) | `training/mugdata-manifest.json` (`noncommercial` per photo) |
| Open Images V7 masks and photos | masks CC BY 4.0; photos CC BY 2.0 | `training/openimages-manifest.json` |
| PD12M, Megalith | CC0, Public Domain Mark | `training/mugdata-manifest.json` |
| CommonCatalog | CC BY | `training/mugdata-manifest.json` |
| Amazon Berkeley Objects | CC BY 4.0, credit Amazon.com | `training/mugdata-manifest.json` |
| Objaverse, Google Scanned Objects meshes (cup wall profiles) | CC BY / CC BY 4.0 | `training/synth/profile-bank.json` |
| Poly Haven table textures and room panoramas (the synthetic scenes' tables, light and reflections, from seed 70000) | CC0 | `training/synth/assets-manifest.json`; the files are in `training/data/synth-assets/` (made by `training/synth/make-assets.py`, not in git) |
| Sketchfab cup models (cup wall profiles; fetched through the Objaverse 1.0 mirror, none tagged NoAI) | per model: CC BY 4.0, CC BY-SA 4.0 or CC BY-NC 4.0, author and link per model | `training/sketchfab-manifest.json`, `training/synth/profile-bank.json`; the meshes stay in `training/data/sketchfab/` (not in git) |
| Toys4K meshes (cup wall profiles; Stojanov et al. 2021) | no licence stated; its README asks that the data not be distributed. Used in training only: the measurements stay on the training machines (`training/data/profile-bank-local.json`, not in git) | `training/synth/profile-bank.json` keeps only the ids |
| YCB-Video rig photos and meshes | CC BY 4.0 | `eval/gold3d/` |
| The owner's own photos | the owner's | `eval/handmade/own/`, `training/own-manifest.json` |

## Tools used in training (not shipped)

| What | Licence |
|---|---|
| PyTorch, torchvision | BSD-3-Clause |
| timm (RepViT-M0.9 weights for the cut-out and the reading model; MobileNetV4-Conv-Small and other backbones in trials) | Apache 2.0 |
| BiRefNet, BiRefNet_HR (mask teachers) | MIT |
| SAM 3, `mlx-community/sam3-8bit` (mask teacher, offline) | SAM License (Meta, 2025-11-19) |
| DeepSeek (mask reviews, through its API) | DeepSeek's terms of service |
| esbuild (the build) | MIT |
