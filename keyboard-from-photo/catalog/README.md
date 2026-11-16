# The keyboard catalogue

Sourced specs of the keyboard models the gold set names ([../docs/goal.md](../docs/goal.md)) and every
model the SweClockers study names ([../docs/sweclockers-study.md](../docs/sweclockers-study.md)): size,
heights, typing angle, weight, case, mount, keycaps, switches, extras, colours, and whether a
Nordic ISO version is sold. A gold entry whose model is identified takes that model's numbers from
here, so a 3D board can be built at the right size; nothing in a gold answer is guessed from the
model name.

## Layout

```
catalog/
├── README.md     this page
├── boards.json   the models: `about` (conventions) and `models` (one entry per model, with its sources)
├── swedish-retail.json   the keyboards on sale at Swedish shops (Prisjakt's listings: Inet, Webhallen, Komplett,
│                 Elgiganten, NetOnNet, Proshop, MediaMarkt, Kjell & Company, Dustin ...): size, Nordic legends or not,
│                 switches, the look and layout the library holds for each, or the standard ISO layout that stands in
│                 (make-swedish-retail.py, from training/sources/keyboard-catalog-*.csv; tests/test_swedish_retail.py
│                 builds every layout the Nordic ones need in Swedish, Norwegian and Danish)
├── make-swedish-retail.py   writes swedish-retail.json
└── looks.json    how each study model looks from the factory, as keyboard/1 pieces for the synthetic
                  boards: layout ref, cap profile and legends, build, case, stock colourways (hex), and
                  what the builder cannot draw yet; `about` sums up refs matched and layouts missing
```

## An entry in boards.json

```json
{
  "id": "keychron-q1",
  "priority": 1,
  "brand": "Keychron",
  "model": "Q1",
  "variant": "the version the numbers are for",
  "releaseYear": null,
  "formFactor": "75",
  "layouts": ["ANSI", "ISO"],
  "nordicIso": {"value": true, "note": "what the source says", "source": "https://..."},
  "keyCount": null,
  "dimensionsMm": {"width": 327.5, "depth": 145, "heightFront": 20.7, "heightBack": 31.8, "height": null},
  "typingAngleDeg": 5.2,
  "weightG": 1724,
  "caseMaterial": "...", "mount": "...",
  "keycaps": {"profile": "...", "material": "...", "legends": "..."},
  "switches": [], "extras": [], "connectivity": [], "colours": [],
  "sources": [{"url": "https://...", "what": "which numbers this page gave"}],
  "notes": "conflicts between sources, what is with or without keycaps, versions not covered"
}
```

`dimensionsMm.width` is the long (left-right) side, `depth` front to back; `heightFront` and
`heightBack` are case heights, and `notes` says whether keycaps are included. A model sold in
several sizes keeps one block per size inside `dimensionsMm` (e.g. `"tkl": {...}`), and `variants`
where the source lists them. `priority` 1-39 follows the named boards' order in the goal; 40-74 are the
rest of the study's models in the study table's order. The Apple designs the goal names (`apple-...`, added
2026-10-31) have `priority` null and a `pitchMm` ({value, source}) where a source gives the key pitch;
a computer's or laptop's size is the whole machine.

## An entry in looks.json

One entry per row of the study's model table (78), in its order; `boards` holds one look per product
the row names that looks different (Logitech G815, G513 and G413 are three).

```json
{
  "studyRank": 17, "studyRow": "Keychron Q1", "catalogId": "keychron-q1",
  "boards": [{
    "product": "Q1 Max",
    "form": {"size": "75", "arrangement": "row-stagger", "split": "unibody", "height": "standard"},
    "layout": {"ref": "qmk:75_ansi", "isoRef": "qmk:75_iso", "match": "closest",
               "functionRow": "gapped", "arrows": "inverted-t-dropped", "navCluster": "column", "numpad": "none", "bottomRow": "6.25u",
               "differences": ["F-row gapped ...", "knob top right ..."], "missingLayout": "75_ansi_gapped_knob"},
    "layoutsSold": {"ansi": true, "iso": true, "nordicIso": true, "note": "...", "source": "https://..."},
    "keycaps": {"profile": "ksa", "profileName": null, "material": "pbt",
                "legends": {"method": "double-shot", "placement": "top-left", "shineThrough": false}, "note": "...", "source": "https://..."},
    "build": {"real": "mx-plate-pcb", "mechanism": "gateron-ks-9", "drawAs": "mx-plate-pcb", "note": "...", "source": "https://..."},
    "case": {"material": "aluminium", "finish": "anodised", "keyExposure": "framed", "note": "...", "source": "https://..."},
    "colourways": [{"name": "Carbon Black", "case": "#303337", "alphaCap": "#dcddde", "alphaLegend": "#1e2023",
                    "modifierCap": "#3a4250", "modifierLegend": "#e8e8e8", "accentCap": "#4fb6b8", "accentKeys": ["esc", "enter"],
                    "basis": "from product photo", "photo": "https://...jpg", "page": "https://..."}],
    "cannotDraw": [{"what": "knob", "detail": "rotary knob top right"}],
    "notes": "..."
  }]
}
```

- Values in `form`, `layout`, `keycaps`, `case` and `build.mechanism` use keyboard/1's enums and
  mechanisms.json's keys, so a synthetic board can copy them. `layout.match` is `exact` (a library
  ref has the same key positions), `closest` (the ref plus `differences`) or `none`;
  `missingLayout` names the layout the library lacks (shared names across boards), null when exact
  or when the board could not be counted from a top-down photo.
- `build.real` is what the board really is (mx-plate-pcb, choc-v1-plate-pcb, rubber-dome-membrane,
  scissor-membrane, low-profile-mx, hall-effect, optical, topre, buckling-spring, alps, other);
  `drawAs` is the nearest build the builder has.
- Colourways are the maker's own colour names with hex colours read off a maker photo (`basis`
  "from product photo", or retailer/review photo when no maker photo was found) at `photo`. This is a
  looks guide, so photo readings are allowed here, unlike boards.json; legend colours are null where
  the photo's RGB lights the legends. Keycap, build and case fields cite `source`; a value only seen
  in a photo says so in `note`.
- `cannotDraw` tags: knob, roller-or-wheel, screen, display-strip, side-printed-legends, light-bar,
  split-case, tenting, thumb-cluster-angled, numpad-left, macro-keys, media-buttons, wrist-rest,
  two-tone-case, transparent-case, layout-missing, topre-mechanism, hall-effect-mechanism,
  optical-mechanism, buckling-spring-mechanism, low-profile-switch, badge-or-plate-logo, other.

## The sources rule

Every number cites a source in the entry's `sources` (the manufacturer's page first, then reviews
and retailers), and `notes` records where sources disagree. A value no fetched source states is
`null`: never estimated, never filled in from a photo or a similar model. Unit conversions are
exact (1 in = 25.4 mm, 1 lb = 453.59237 g), rounded to 0.1. A value read from a search snippet of
the cited page, because the page itself could not be fetched, is flagged in `notes`.

The first version was gathered on 2026-10-29 from the pages listed in each entry; the study's
remaining models and looks.json on 2026-10-30.
