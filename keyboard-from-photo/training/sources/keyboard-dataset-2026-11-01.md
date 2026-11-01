# Keyboard dataset (export of 1 Nov 2026)

This dataset is for Vidar's photo-to-3D keyboard and keycap tool (SweClockers x ASUS AI contest, 3D track). It is for non-commercial use.

It contains three files:

| File | Rows | What it is |
|---|---|---|
| `keyboard_catalog_structured.csv` | 20,067 | One row per keyboard model or keycap set, from the 1970s to 2026, with specs, sizes and one reference image link. |
| `keyboard_photos_structured.csv` | 8,436 | A photo master: individual photos, each with a known licence, author and page, for training and evaluation. |
| `README.md` | – | This file. |

Both CSVs are UTF-8 and comma-separated, with a header row. A boolean column holds `TRUE` or is empty; there is never a `FALSE`. Lists inside a cell are separated by `;`. Numbers carry no units.

## 1. keyboard_catalog_structured.csv

The file is sorted by group, then brand, then model. Breakdown by group:

| group | rows |
|---|---|
| commercial | 4,354 |
| custom | 11,849 |
| keycap_set | 2,628 |
| vintage_unusual | 1,236 |

Summary:
- **Images:** 14,279 rows have an image link. 225 of those have a free licence (`image_usable_for_training`); the rest are reference only.
- **Dimensions:** 1,124 rows have dimensions.
- **Nordic layout:** 1,163 rows are available in a Nordic layout.

| column | meaning |
|---|---|
| id | Stable ID per row: a group prefix (`COM`, `CUS`, `VIN` or `KEY`) plus a number, e.g. `CUS-00042`. IDs are only stable for this export. |
| group | One of `commercial`, `custom`, `vintage_unusual` or `keycap_set`. `custom` covers QMK/VIA boards, enthusiast kits, and group buys and interest checks. |
| brand | Manufacturer or designer. Forum-only rows use `Geekhack GB`, `Geekhack IC` or `Keebtalk`, and Wikipedia rows use `Wikipedia`. |
| model | Model name. |
| variant | QMK folder or revision, where there is one. |
| skus | SKUs and USB VID:PID values, separated by `;`. |
| year_from / year_to | Integer years. `year_to` is empty when only one year is known. Shopify years are the date the product was first listed. |
| form_factor | See the vocabulary below. Empty when unknown, which is about 60% of rows. |
| layouts | `;` list of `ANSI`, `ISO`, `ISO-Nordic`, `ISO-DE`, `ISO-UK`, `JIS`, `FR`, `ES`, `IT`, `AZERTY` and others. |
| nordic_available | `TRUE` if a Swedish, Finnish, Norwegian or Danish layout is sold. |
| switch_type | Free text, e.g. `mechanical (QMK custom PCB)`, a Cherry MX colour, or optical. |
| keycap_profile | OEM, Cherry, SA, XDA, DSA, MDA, KAT and so on, where known. |
| connection | Wired, wireless, Bluetooth or tri-mode, where known. |
| width_mm, depth_mm, height_mm | Size in millimetres, sorted so that width ≥ depth ≥ height. Values over 1000 were rejected. |
| weight_g | Weight in grams, where known. |
| image_url | One representative image link. The image itself was not downloaded. |
| image_source | Where the link came from, e.g. Prisjakt, a shop, a QMK readme, Deskthority, Geekhack, Keebtalk, Wikipedia or webwit.nl. |
| image_licence | The licence text as found. |
| image_usable_for_training | `TRUE` only for public domain, CC0 or CC BY / CC BY-SA images without NC or ND. Everything else is reference only. |
| source_url | The main page the row was built from. |
| sources | `;` list of every source that contributed to the row. |
| notes | Extra details: QMK maintainer, key count, Prisjakt properties, Deskthority categories, the original forum title. |

**form_factor vocabulary:** `full_size`, `96_percent`, `tkl` (80%/87-key), `75_percent`, `65_percent`, `alice_70_percent`, `60_percent`, `40_percent` (40–50%), `split`, `ortholinear`, `numpad_macropad`.

## 2. keyboard_photos_structured.csv

This is built from `keyboard_photos.csv`. Duplicate image links were removed.

| column | meaning |
|---|---|
| id | Source-prefixed ID, e.g. `ov:` for Openverse. |
| image_url | Direct link to the image file. |
| page_url | The page that shows the licence and author. |
| licence | e.g. `Public domain`, `CC0`, `CC BY 2.0`, `CC BY-SA 4.0`, `CC BY-NC-ND`. |
| licence_url | Link to the licence text. |
| author | Credit line, where known. |
| source | Wikimedia Commons, Deskthority wiki, webwit.nl, Open Images V7/flickr, Openverse/flickr, Europeana, telcontar.net, Kaboompics, StockSnap, Tekniska museet (Kringla) and others. |
| kind | `normal_membrane`, `mechanical`, `vintage`, `ergonomic`, `chiclet`, `foldable`, `ortholinear`, `special_unusual` or `other`. |
| full_view_confidence | `high` when the whole keyboard is visible, viewed from the top or at an angle; otherwise `medium`. 2,971 photos are `high`. |
| width_px, height_px | Image size in pixels. |
| bbox_fraction | For Open Images rows only: the share of the frame the keyboard's bounding box covers. |
| dataset | `Open Images V7` where the photo came from that dataset; otherwise empty. |
| title | The original title or caption. |

## 3. Licences: what you may train on

- **Free to train on:** public domain, PDM and CC0, plus Kaboompics and Burst, whose licences are free with no attribution needed. Use these without conditions.
- **Free to train on, with credit:** CC BY and CC BY-SA (any version). Keep the `author`, `licence` and `page_url` values and credit them in your contest write-up or a credits file. CC BY-SA means that if you publish the images themselves, or edited versions, they must stay under the same licence; a trained model is generally not treated that way, but credit anyway.
- **Avoid NC and ND:** CC BY-NC, BY-NC-SA, BY-ND and BY-NC-ND make up about 180 photos. The contest is non-commercial, so NC is arguably acceptable, but it is safest to exclude them, and ND forbids edited versions.
- **Reference only:** everything from shops, retailers (Prisjakt, Webhallen), vendor pages, QMK readmes, Geekhack and Keebtalk. This is most catalogue images. Use them to look things up and to check your own results, not as training data. Deskthority wiki images often carry a CC licence, but it was not checked per file, so they count as reference only until you open the file page.
- **webwit.nl:** declared public domain by the site.

In the photo master, about 8,250 photos have a free licence (no NC or ND), and about 2,930 of those are `high` full-view.

## 4. Main sources

- **Custom boards:** QMK firmware (keyboards.json and readmes), the VIA keyboards repo, GitHub project READMEs, and vendor Shopify stores (Keychron, Cannonkeys, NovelKeys, Divinikey, Candykeys, KBDfans, Keebmaker, Splitkb, Mechboards, Yushakobo and more).
- **Nordic retail:** Prisjakt.nu (product sizes and images) and Webhallen.
- **Vintage and unusual:** the Deskthority wiki, webwit.nl, Wikimedia Commons, Wikipedia infoboxes and telcontar.net.
- **Group buys:** Geekhack (group buys and interest checks) and Keebtalk.
- **Other:** Wikidata and RTINGS names.

All of these are public pages. robots.txt was respected throughout, and Reddit, Inet's API and other blocked sites were skipped.

## 5. Known caveats

- **Dimensions are approximate.** They are retailer or spec-sheet values; some include a wrist rest, some do not, and some depths are missing.
- **Some QMK and VIA photos are matched by name or folder,** so a photo can show a sibling revision or a different case colour.
- **Forum images (Geekhack, Keebtalk) are often renders,** collages or close-ups, not clean product photos. Some forum "models" are threads rather than single products.
- **About 1,000 Prisjakt image links were built from the product ID.** A random sample of 20 all loaded.
- **The photo master only keeps images at least 800 px on the long side.** This rule excluded COCO, whose images are about 640 px. Open Images rows carry `bbox_fraction`, which you can use to crop.
- **Form factor is missing for about 60% of rows.** Brand spelling is normalised only roughly, so near-duplicates may remain across sources.

## 6. Suggestions for training

1. **Build the training set** from `keyboard_photos_structured.csv`: keep `full_view_confidence = high`, drop licences containing NC or ND, and keep the attribution columns.
2. **Add catalogue images** where `image_usable_for_training = TRUE`.
3. **Use reference-only images for evaluation,** to compare your 3D output against known models; don't train on them.
4. **Use the catalogue for size priors:** median width by `form_factor` gives realistic scale for reconstruction (e.g. full_size ≈ 440 mm, tkl ≈ 360 mm, 65_percent ≈ 315 mm).
5. **Use `layouts` and `keycap_profile` as labels** for a classifier or conditioning step, and `kind` to balance the classes so they are not dominated by membrane and office keyboards.
