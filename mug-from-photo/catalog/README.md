# Catalog: kinds of mugs, their makers and real products

What mugs and cups there are, what they look like and how big they really are, in a set
format. It is what the rest of SeeMugg measures against:

- **training**: the synthetic generator can draw each kind at its real proportions, so the
  models see espresso cups, tankards and chawan, not only straight mugs;
- **labels**: a photo's review can name its kind (the review form's words come from here);
- **reading**: where a photo is unclear, the reader can assume the shape of the kind it sees
  (a Teema mug is a near-straight 83 × 80 mm cylinder);
- **scoring and reference models**: real products with sourced sizes are the truth that
  reference 3D models are built to and that results are checked against.

## Layout

```
catalog/
├── README.md
├── schema/
│   ├── vocabulary.schema.json   every word the catalog uses, with what it means: profile families,
│   │                            rims, bases, handle kinds, walls, materials, features, scope, and
│   │                            what mug/1 cannot express yet ("gaps")
│   ├── type.schema.json         a kind of mug: shape, proportions, handle, rim, base, walls, sizes
│   ├── manufacturer.schema.json a maker: country, founded, owner, lines; every fact sourced
│   └── product.schema.json      a real product, one per size, every number sourced
├── types.json                   the kinds (64 so far: coffee, everyday, tea, East Asian, beer,
│                                specialty, outdoor and travel)
├── manufacturers.json           the makers (Rörstrand, Arabia, Iittala, Gustavsberg, ...)
├── products.json                real mugs with measured sizes and their sources
└── validate.mjs                 checks all three against the schemas and each other
```

## The rules

- **No invented numbers.** A product's sizes come from a cited page (manufacturer first,
  then retailers' spec sheets, then museum records); what is not found is `null`.
- A type's sizes are typical ranges. `size.basis` says where they come from: `source`
  (cited), `products` (spanning the sourced products of that type) or `estimate` (not yet
  backed). `validate.mjs` lists every product outside its type's range, so estimates get
  corrected by real products, never the other way round.
- Proportions are ratios (`heightToRim` = height / rim diameter, `rimToBase` = rim / base
  diameter), so they apply at any size; real sizes are millimetres and millilitres.
- `scope` says what the app should do with a photo of the kind: `build` it, `approximate`
  it (with what is lost in `mug1.missing`), or `refuse` it (known, so the gate learns it).
- All mugs are currently built at 80 mm (mug/1 has no real size); that gap applies to every
  type and is not repeated per type.
- Keys and descriptions are in English; `nameSv` is the Swedish name for anything shown in
  the app.

## Commands

```bash
node mug-from-photo/catalog/validate.mjs     # errors fail; "look:" lines are findings to check
node --test mug-from-photo/tests/catalog.test.mjs
```
