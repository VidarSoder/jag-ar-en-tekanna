# Corpus: real keyboards in keyboard/1

A stress test for the schema: real keyboards chosen to span every size, layout standard,
ergonomic form, laptop, vintage, gaming and special-purpose board, one JSON file each. Each
instance is minimal: the required fields plus what stresses the schema, with `detail: structure`
(no colours). Its `notes` say what it stresses and what the draft schema (before the revision of
2026-10-29) could not say. Facts are from general knowledge unless a provenance entry cites a
source; nothing here is a measurement unless cited. `validate.py` checks every file.

Apple has a section of its own with one record per keyboard design (the owner's request); where
the Swedish ISO variant changes the keys (§ at E00, < > at B00, the narrow Return) that variant is
recorded. Gap codes R1-R8 are what the Apple pass found the first revision could not say; the
schema now says them too.

## Gap codes (what the draft could not say)

**A: Pieces**

- A1: more than two pieces, or pieces other than left/right halves
- A2: tent, tilt or placement per piece that the builder builds (draft: tentDeg on symmetric halves only, flagged approximate)
- A3: hinged, magnetic or detachable joins between pieces
- A4: a piece that is a lid, stand, palm rest, key guard, skin, cover or tablet

**B: 3D key placement**

- B1: key wells and curved or arced key surfaces
- B2: per-key height, tilt or full 3D pose
- B3: clusters of keys with their own pose (thumb clusters, finger clusters, tilting modules, angled halves)
- B4: keys on another face of a body (handheld)

**C: Key shapes and ranges**

- C1: round or oval keys
- C2: keys of arbitrary outline
- C3: named key shapes (ISO / big-ass Enter, stepped) without coordinates
- C4: coordinates, sizes or key counts beyond the draft's ranges, or a pitch far from 19 mm

**D: Key kinds and switches**

- D1: multi-directional keys
- D2: keys with a display
- D3: zero-travel keys, or buttons in the key grid
- D4: a sensor in a key (Touch ID)
- D5: a different switch on some keys
- D6: analog (Hall effect, analog optical) switches

**E: Keycaps**

- E1: mixed profiles or per-key cap height
- E2: cap construction (two-piece cover, relegendable, display, moulded sheet, typewriter rim)
- E3: a profile outside the draft's list (typewriter, rubber, HiPro)

**F: Legends**

- F1: a legend language outside the draft's list, or several scripts on one cap
- F2: printed letter arrangements (Dvorak, Colemak, steno, alphabetical, kana input)
- F3: legend positions beyond main/shift/altgr/front (fourth level, front-left/right, per-script)
- F4: legends printed on the case beside the keys
- F5: pictogram legends

**G: Layout vocabulary**

- G1: a size class beyond 100% or below 40%, or blocks the size class does not imply (left F-block, F13-F24, macro column)
- G2: layout variant values the draft lacked (JIS/KS bottom rows, half-height or left F-keys, split or half-height arrows, left nav block, detached numpad, vertical Enter)
- G3: a layout standard of its own ('other')
- G4: changing a few keys of a named layout without listing every key (patch)

**H: Controls and screens**

- H1: control kinds the draft lacked (dial, joystick, thumbstick, d-pad, scroll wheel, touch strip, lever, toggle, fingerprint reader)
- H2: several screens, or screens on another piece (lid, fold-up panel, dock)
- H3: controls with a size, a count or on another piece

**I: Case**

- I1: a side profile apart from the outline (wedge, curved, bowl, dome)
- I2: case materials the draft lacked (fabric, leather, silicone, PCB only, magnesium)
- I3: flexible, foldable or rollable bodies
- I4: what the case integrates (computer, drive, printer, card reader)
- I5: exact geometry from an open source file

**J: Form**

- J1: integration in another device (laptop, computer, tablet cover, handheld, machine)
- J2: one-handed
- J3: chorded or steno entry
- J4: arrangement values the draft lacked (finger-cluster, freeform)

**R: Found by the Apple pass: what the first revision (564e166) still could not say, now added**

- R1: several connectors, hub and pass-through ports, ADB, Lightning, Smart Connector (found in the Apple pass)
- R2: Apple's narrow ISO Return as a named shape (found in the Apple pass)
- R3: Apple's chiclet bottom row (fn/globe, control, option, command) as a named variant (found in the Apple pass)
- R4: a function row on a detached body (found in the Apple pass)
- R5: full-height left/right with half-height up/down arrows (found in the Apple pass)
- R6: keys under one continuous fabric cover (found in the Apple pass)
- R7: a translucent case finish and a battery-tube side profile (found in the Apple pass)
- R8: a key pitch known to differ from 19.05 mm but not sourced (null pitch; found in the Apple pass)

Every instance also needed the draft's required colours and keycap profile, which a structure-only record does not have (now `detail: structure`).

## The 184 keyboards

### Sizes and form factors (28)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [filco-majestouch-2-tkl-ansi.json](filco-majestouch-2-tkl-ansi.json) | Filco Majestouch-2 TKL, ANSI | the plain TKL baseline: a reader's core fields and a QMK community layout are enough. | baseline |
| [cherry-g80-3000-iso-de.json](cherry-g80-3000-iso-de.json) | Cherry G80-3000, German ISO, stepped Caps Lock | a 100% ISO board whose Caps Lock is a stepped cap: one key changed on a standard layout. | C3, G4 |
| [leopold-fc980m.json](leopold-fc980m.json) | Leopold FC980M (1800-compact) | 96%/1800: all 100% blocks pushed together, numpad integrated. | baseline |
| [keychron-q5-iso.json](keychron-q5-iso.json) | Keychron Q5, ISO with knob (96%) | 96% ISO with a rotary knob in a key position. | baseline |
| [keychron-k2-ansi.json](keychron-k2-ansi.json) | Keychron K2, ANSI (75%) | the common 75% baseline the reader must fill from one photo. | baseline |
| [meletrix-zoom75.json](meletrix-zoom75.json) | Meletrix Zoom75 | a recessed 75% whose case is a wedge seen from the side; the draft mixed side shape into the outline enum. | I1 |
| [glorious-gmmk-pro.json](glorious-gmmk-pro.json) | Glorious GMMK Pro (75%) | 75% with a knob in the top-right key position and light strips along the sides. | baseline |
| [asus-rog-azoth.json](asus-rog-azoth.json) | ASUS ROG Azoth (75%, OLED) | 75% with an OLED panel and a control knob above the nav column. | baseline |
| [qwertykeys-neo65.json](qwertykeys-neo65.json) | Qwertykeys Neo65 (65%) | 65% baseline. | baseline |
| [kbdfans-tofu60-split.json](kbdfans-tofu60-split.json) | KBDfans Tofu60, split Backspace and right Shift | 60% with split Backspace and split right Shift picked from a QMK variant layout. | baseline |
| [wooting-60he.json](wooting-60he.json) | Wooting 60HE (60%, Hall effect) | 60% with analog Hall-effect switches (the draft could name the family but not that keys report depth). | D6 |
| [wooting-two-he.json](wooting-two-he.json) | Wooting Two HE (100%, Hall effect) | a full-size analog board: the same switch facts as the 60HE on a 100% layout. | D6 |
| [vortex-core.json](vortex-core.json) | Vortex Core (40%, row-staggered) | a row-staggered 40% with a split space bar. | baseline |
| [olkb-planck.json](olkb-planck.json) | OLKB Planck (40% ortholinear, 2u space) | 40% ortholinear with a 2u space (QMK planck_mit). | baseline |
| [olkb-preonic.json](olkb-preonic.json) | OLKB Preonic (5x12 ortholinear) | a 5-row ortholinear grid: the size class comes from the taxonomy's ortho rule. | baseline |
| [gherkin-30.json](gherkin-30.json) | Gherkin (30-key 3x10 ortholinear) | a 30% board: three rows of ten keys, no number row, no bottom row. | G1 |
| [keychron-q0-numpad.json](keychron-q0-numpad.json) | Keychron Q0 (numpad) | a stand-alone numpad with its 2u keys. | baseline |
| [elgato-stream-deck-mk2.json](elgato-stream-deck-mk2.json) | Elgato Stream Deck MK.2 | a macropad whose 15 keys are LCD screens under clear caps. | D2, E2 |
| [novelkeys-big-switch.json](novelkeys-big-switch.json) | NovelKeys Big Switch (one key) | a keyboard of one oversized key: the smallest macropad and a key far from 19 mm pitch. | C4 |
| [doio-kb16.json](doio-kb16.json) | DOIO KB16 macropad (16 keys, 3 knobs, OLED) | a macropad with knobs of two sizes and a screen beside a 4x4 grid. | H3 |
| [mode-eighty.json](mode-eighty.json) | Mode Eighty (TKL with F13) | TKL with an F13 key in the F-row (QMK tkl_f13 family). | baseline |
| [southpaw75.json](southpaw75.json) | Southpaw75 (numpad on the left) | a southpaw board: numpad left of the alphas. | baseline |
| [ibm-model-m-ssk.json](ibm-model-m-ssk.json) | IBM Model M SSK (space-saving) | a TKL-size Model M with two-piece caps. | E2 |
| [keychron-q6-iso-sv.json](keychron-q6-iso-sv.json) | Keychron Q6, ISO, Swedish legends (100%) | the Nordic 100% baseline: iso + sv-SE. | baseline |
| [varmilo-va87m.json](varmilo-va87m.json) | Varmilo VA87M (TKL) | TKL baseline from the owner's study. | baseline |
| [anne-pro-2.json](anne-pro-2.json) | Anne Pro 2 (60%) | 60% baseline from the owner's study. | baseline |
| [leopold-fc660m.json](leopold-fc660m.json) | Leopold FC660M (65% with gapped arrows) | a 65% whose arrow cluster stands apart: available as a KLE preset. | baseline |
| [tgr-jane-v2-wkl.json](tgr-jane-v2-wkl.json) | TGR Jane v2 (TKL, winkeyless) | a WKL bottom row from a QMK variant. | baseline |

### Layout standards and languages (18)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [logitech-mx-keys-fr-azerty.json](logitech-mx-keys-fr-azerty.json) | Logitech MX Keys, French AZERTY | AZERTY legends on an ISO chiclet board with spherical dishes. | F2 |
| [ducky-one-3-uk.json](ducky-one-3-uk.json) | Ducky One 3, UK ISO | UK ISO legends on a floating-key board. | baseline |
| [logitech-mx-keys-de-ch.json](logitech-mx-keys-de-ch.json) | Logitech MX Keys, Swiss | Swiss German legends. | baseline |
| [topre-realforce-r2-jis.json](topre-realforce-r2-jis.json) | Topre Realforce R2, JIS full size (kana legends) | JIS 106/108: short space between Muhenkan/Henkan/Kana keys, Latin and kana on every cap. | F1, F3, G2, G4 |
| [pfu-hhkb-professional-jp.json](pfu-hhkb-professional-jp.json) | PFU HHKB Professional JP | a compact JIS board with arrows and a short space flanked by many thumb keys. | G2 |
| [fujitsu-fmv-kb611-thumb-shift.json](fujitsu-fmv-kb611-thumb-shift.json) | Fujitsu FMV-KB611 (thumb-shift / Oyayubi) | a JIS-family board with two thumb-shift keys beside a short space (three bars in the space row) and NICOLA kana legends. | F2, G2 |
| [logitech-k120-pt-br-abnt2.json](logitech-k120-pt-br-abnt2.json) | Logitech K120, Brazilian ABNT2 | ABNT2: the extra key left of a short right Shift and an extra numpad key. | baseline |
| [leopold-fc900r-ko.json](leopold-fc900r-ko.json) | Leopold FC900R, Korean (KS) | Korean: Hangul beside Latin on each letter cap, Han/Yeong and Hanja keys beside the space. | F1, G2 |
| [logitech-k120-ru.json](logitech-k120-ru.json) | Logitech K120, Russian | Latin and Cyrillic on every letter cap (QWERTY + JCUKEN). | F1, F2, F3, G4 |
| [microsoft-wired-600-ar.json](microsoft-wired-600-ar.json) | Microsoft Wired Keyboard 600, Arabic | Arabic script beside Latin. | F1 |
| [microsoft-wired-600-he.json](microsoft-wired-600-he.json) | Microsoft Wired Keyboard 600, Hebrew | Hebrew script beside Latin. | F1 |
| [logitech-k120-th.json](logitech-k120-th.json) | Logitech K120, Thai | Thai Kedmanee: two Thai glyphs plus Latin on one cap. | F1, F3, G4 |
| [logitech-k120-el.json](logitech-k120-el.json) | Logitech K120, Greek | Greek beside Latin. | F1 |
| [logitech-k120-zh-tw.json](logitech-k120-zh-tw.json) | Logitech K120, Traditional Chinese (Zhuyin + Cangjie) | three scripts on one cap: Latin, Zhuyin and Cangjie radicals. | F1, F2, F3, G4 |
| [das-keyboard-4-ultimate.json](das-keyboard-4-ultimate.json) | Das Keyboard 4 Ultimate (blank caps) | blank caps: language 'blank'; also a large volume knob and media buttons. | H3 |
| [typematrix-2030-skin.json](typematrix-2030-skin.json) | TypeMatrix 2030 with a Colemak skin | a straight-column board with Enter and Backspace in the middle and a silicone skin carrying its own (Colemak) legends. | A1, A4, F2, G3 |
| [bigkeys-lx-abc.json](bigkeys-lx-abc.json) | BigKeys LX, alphabetical | an accessibility board with keys about four times the usual area, letters in ABC order. | C4, F2 |
| [clevy-keyboard-keyguard.json](clevy-keyboard-keyguard.json) | Clevy keyboard with key guard | large colour-coded keys and a separate perforated key guard over them. | A1, A4 |

### Ergonomic, split and one-handed (26)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [kinesis-advantage-360.json](kinesis-advantage-360.json) | Kinesis Advantage360 | split key-well halves with thumb clusters, tenting and palm pads. | A2, B1, B3, I1 |
| [kinesis-advantage2-dual-legend.json](kinesis-advantage2-dual-legend.json) | Kinesis Advantage2, QWERTY/Dvorak dual legends | one case with two key wells, two thumb clusters, a row of small rubber-dome F-keys and caps printed with two arrangements. | B1, B3, D5, E1, F2, G2, G4, I1 |
| [dactyl-manuform-4x5.json](dactyl-manuform-4x5.json) | Dactyl Manuform 4x5 (abstracthat generator defaults) | 3D-printed split board whose keys sit on curved columns and rows, tented, with a separately posed thumb cluster; exact geometry exists as source code. | A2, B1, B2, B3, I1, I5 |
| [moergo-glove80.json](moergo-glove80.json) | MoErgo Glove80 | low-profile Choc key wells with a thumb arc, tenting legs and padded palm rests. | A2, B1, B3 |
| [zsa-ergodox-ez.json](zsa-ergodox-ez.json) | ZSA ErgoDox EZ with tilt/tent kit and wrist rests | split halves with rotated thumb clusters, tenting legs and two separate wrist rests. | A1, A2, A4 |
| [zsa-moonlander.json](zsa-moonlander.json) | ZSA Moonlander | a thumb module that tilts on a hinge and a tenting leg per half. | A2, B3 |
| [zsa-voyager.json](zsa-voyager.json) | ZSA Voyager | a low-profile column-staggered split: draft-expressible baseline for splits. | baseline |
| [microsoft-natural-ergonomic-4000.json](microsoft-natural-ergonomic-4000.json) | Microsoft Natural Ergonomic Keyboard 4000 | one case whose two angled halves are tented up into a wave, a space bar spanning both halves, a built-in palm rest, a front riser and a zoom slider. | A2, B3, H1, I1 |
| [microsoft-sculpt-ergonomic.json](microsoft-sculpt-ergonomic.json) | Microsoft Sculpt Ergonomic Keyboard (with numpad and riser) | three pieces: a split-arched main board, a magnetic riser that tilts it, and a separate numpad. | A1, A3, A4, G2, I1 |
| [tgr-alice.json](tgr-alice.json) | TGR Alice | Alice: two angled row-staggered halves in one case, two space bars; each half's angle said once via a cluster. | B3 |
| [keychron-q8.json](keychron-q8.json) | Keychron Q8 (Alice with knob) | an Alice-layout board with a knob. | baseline |
| [dygma-raise.json](dygma-raise.json) | Dygma Raise | a split row-staggered board with large thumb keys and underglow. | baseline |
| [dygma-defy.json](dygma-defy.json) | Dygma Defy | split column-stagger with an arc of eight thumb keys per half and tenting. | A2, B1 |
| [kinesis-freestyle2-vip3.json](kinesis-freestyle2-vip3.json) | Kinesis Freestyle2 with VIP3 lifters and palm supports | two halves on a cable, each on a clip-on tenting lifter with an attached palm support: six pieces. | A1, A2, A3, A4 |
| [uhk-60-v2-modules.json](uhk-60-v2-modules.json) | Ultimate Hacking Keyboard 60 v2 with modules | a split board with clip-on modules: a key cluster with a mini trackball and a right-side trackball module. | A1, A3, H3 |
| [svalboard-lightly.json](svalboard-lightly.json) | Svalboard Lightly | finger clusters of five-way keys on adjustable arms, plus thumb clusters. | A2, B3, D1, J4 |
| [datahand-professional-ii.json](datahand-professional-ii.json) | DataHand Professional II | two units with a well of five-way switches under each fingertip and a thumb cluster, palm rest moulded in. | B3, D1, J4 |
| [charachorder-one.json](charachorder-one.json) | CharaChorder One | two dome-shaped halves joined by a machined aluminium bar, each with nine five-way switches; chorded entry. | A1, D1, I1, J3, J4 |
| [twiddler-3.json](twiddler-3.json) | Tek Gear Twiddler 3 | a handheld one-hand chorder: a 4x3 grid of finger keys on the front face, thumb buttons on the top, a thumb stick. | B4, H1, J1, J2, J3 |
| [maltron-single-hand.json](maltron-single-hand.json) | Maltron single-hand keyboard (left) | a one-handed contoured board: one key well for one hand. | B1, J2 |
| [azeron-cyborg.json](azeron-cyborg.json) | Azeron Cyborg (one-handed gaming keypad) | finger posts with buttons around each fingertip on adjustable towers, and a thumb stick. | B3, D1, H1, J2, J4 |
| [keyboardio-model-100.json](keyboardio-model-100.json) | Keyboardio Model 100 | wooden split halves with an arc of thumb keys (the palm key under each palm sits at the arc's inner end). | B1, B3 |
| [x-bows-nature.json](x-bows-nature.json) | X-Bows Nature | angled halves in one case with Enter, Backspace, Shift and Ctrl in a middle column. | G3 |
| [goldtouch-v2.json](goldtouch-v2.json) | Goldtouch V2 adjustable keyboard | two halves on a lockable ball joint: splay and tent set by the user. | A2, A3, H1 |
| [logitech-ergo-k860.json](logitech-ergo-k860.json) | Logitech Ergo K860 | a curved split keyframe with a built-in palm rest and legs that tilt it front-up (negative tilt). | I1 |
| [splitkb-kyria.json](splitkb-kyria.json) | splitkb Kyria | a split board with an OLED and an encoder on each half and rotated thumb keys. | H2 |

### Custom and enthusiast (9)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [lily58.json](lily58.json) | Lily58 | split with one OLED per half and a rotated inner thumb key. | H2 |
| [sofle.json](sofle.json) | Sofle | split with an OLED and an encoder per half. | H2, H3 |
| [ferris-sweep.json](ferris-sweep.json) | Ferris Sweep (34 keys, no case) | a 34-key split with no case: the PCB is the base, keys float. | G1, I2 |
| [lotus58-glow.json](lotus58-glow.json) | Lotus 58 Glow | split with encoders at several positions, OLEDs and underglow. | H2, H3 |
| [keyboardio-atreus.json](keyboardio-atreus.json) | Keyboardio Atreus | two angled column-staggered halves in one case; one angle per half via clusters. | B3 |
| [kbd75-v2.json](kbd75-v2.json) | KBDfans KBD75 v2 | 75% baseline from the owner's study. | baseline |
| [mode-envoy.json](mode-envoy.json) | Mode Envoy (65%) | 65% baseline. | baseline |
| [epomaker-th80-pro.json](epomaker-th80-pro.json) | Epomaker TH80 Pro (75% with knob) | 75% with a knob; named in the owner's study. | baseline |
| [big-ass-enter-ansi-custom.json](big-ass-enter-ansi-custom.json) | Cherry G80-1000-style ANSI with big-ass Enter (as the KLE preset) | the big-ass Enter by name on an otherwise standard 104-key layout. | C3 |

### Low-profile, chiclet, laptops and tablets (8)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [lenovo-thinkpad-t420.json](lenovo-thinkpad-t420.json) | Lenovo ThinkPad T420 (7-row keyboard) | a laptop with a TrackPoint between G, H and B, three mouse buttons and a touchpad, and a 6-key nav block. | A3, A4, H3, J1 |
| [lenovo-thinkpad-x1-carbon-gen9.json](lenovo-thinkpad-x1-carbon-gen9.json) | Lenovo ThinkPad X1 Carbon Gen 9 | a chiclet laptop with TrackPoint and a fingerprint reader beside the keys. | A3, A4, H1, J1 |
| [logitech-mx-keys-s.json](logitech-mx-keys-s.json) | Logitech MX Keys S | chiclet caps with spherical dishes (draft could say it). | baseline |
| [nuphy-air75-v2.json](nuphy-air75-v2.json) | NuPhy Air75 V2 | low-profile mechanical 75%. | baseline |
| [lofree-flow.json](lofree-flow.json) | Lofree Flow | low-profile mechanical 84-key board from the owner's study. | baseline |
| [microsoft-surface-pro-type-cover.json](microsoft-surface-pro-type-cover.json) | Microsoft Surface Pro Type Cover | a fabric-covered flexible keyboard on a magnetic hinge strip that also folds up against a tablet. | A1, A3, A4, I2, I3, J1 |
| [logitech-k380.json](logitech-k380.json) | Logitech K380 | round keycaps. | C1, G4 |
| [microsoft-universal-foldable.json](microsoft-universal-foldable.json) | Microsoft Universal Foldable Keyboard | two halves on a hinge that folds the keyboard shut. | A3, I3 |

### Vintage, terminals and home computers (19)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [ibm-model-f-xt.json](ibm-model-f-xt.json) | IBM Model F XT (PC keyboard, 83 keys) | F-keys in a two-column block on the left, a tall vertical Enter, numpad merged with nav, two-piece caps. | E2, G1, G2, G3 |
| [ibm-model-f-at.json](ibm-model-f-at.json) | IBM Model F AT (84 keys) | left F-block, big L-shaped Enter, separate numpad. | G2, G3 |
| [ibm-model-f-122.json](ibm-model-f-122.json) | IBM Model F 122-key terminal keyboard | two rows of F-keys (F1-F24) and a 10-key block on the left: more blocks than a 100% board. | E2, G1, G2, G3 |
| [ibm-3278-beam-spring.json](ibm-3278-beam-spring.json) | IBM 3278 beam spring keyboard | very tall beam-spring keys and a heavy terminal case. | E2, G1, G3 |
| [symbolics-space-cadet.json](symbolics-space-cadet.json) | Symbolics Space-cadet keyboard | front-printed Greek and symbol legends at three front positions, many modifier keys. | F3, G3 |
| [northgate-omnikey-102.json](northgate-omnikey-102.json) | Northgate OmniKey/102 | F-keys both on the left and on top. | G1, G2 |
| [sun-type-5.json](sun-type-5.json) | Sun Type 5 keyboard | a 10-key block left of the alphas (Stop, Again, Props ...) and diamond Meta keys. | F5, G1, G2 |
| [dec-lk201.json](dec-lk201.json) | DEC LK201 (VT220) | grouped F6-F20 with Help/Do, an editing keypad, PF1-PF4 numpad: a terminal's own layout. | G1, G2, G3 |
| [commodore-64.json](commodore-64.json) | Commodore 64 | the case is the computer; F-keys in a column on the right; PETSCII graphics printed on key fronts. | F3, G3, I4, J1 |
| [sinclair-zx-spectrum-48k.json](sinclair-zx-spectrum-48k.json) | Sinclair ZX Spectrum 48K | rubber keys moulded in one sheet, BASIC keywords printed on the case above and below each key. | E2, E3, F4, I4, J1 |
| [sinclair-zx81.json](sinclair-zx81.json) | Sinclair ZX81 | a flat touch membrane: printed keys with no travel and no caps. | D3, E2, I4, J1 |
| [bbc-micro-model-b.json](bbc-micro-model-b.json) | Acorn BBC Micro Model B | the case is the computer; a row of red function keys with a holder for a printed legend strip above them. | G3, I4, J1 |
| [raspberry-pi-400.json](raspberry-pi-400.json) | Raspberry Pi 400 | a modern computer inside a compact keyboard. | I4, J1 |
| [commodore-amiga-500.json](commodore-amiga-500.json) | Commodore Amiga 500 | the case is the computer with a floppy drive in its side. | G3, I4, J1 |
| [azio-retro-classic.json](azio-retro-classic.json) | Azio Retro Classic (typewriter keys, leather top) | round typewriter-style caps with metal rims and a leather-covered top plate. | C1, E2, E3, I2 |
| [qwerkywriter-s.json](qwerkywriter-s.json) | Qwerkywriter S | typewriter-style round keys, a tablet slot and a carriage-return lever. | C1, E3, H1 |
| [perkins-brailler.json](perkins-brailler.json) | Perkins Brailler | a Braille writer: six dot keys, space, backspace and line-space keys on a heavy metal machine with paper knobs. | G3, H1, J1, J3 |
| [microwriter.json](microwriter.json) | Microwriter (1978) | six chord keys under one hand and a one-line display. | H2, J1, J2, J3 |
| [engelbart-chord-keyset.json](engelbart-chord-keyset.json) | Engelbart chord keyset (1968) | five long piano-like keys pressed in chords. | G3, J3 |

### Gaming and built-in pointing devices (17)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [logitech-g915-full.json](logitech-g915-full.json) | Logitech G915 (full size) | a column of G-keys left of the alphas, flat media buttons and a volume roller. | D3, G1 |
| [corsair-k95-rgb-platinum-xt.json](corsair-k95-rgb-platinum-xt.json) | Corsair K95 RGB Platinum XT | six macro keys on the left, a volume roller, a light bar and a clip-on wrist rest. | A3, A4, G1 |
| [razer-blackwidow-v4-pro.json](razer-blackwidow-v4-pro.json) | Razer BlackWidow V4 Pro | macro keys left, a command dial, a media roller and a magnetic wrist rest with its own lighting. | A3, A4, G1, H1 |
| [razer-huntsman-v3-pro.json](razer-huntsman-v3-pro.json) | Razer Huntsman V3 Pro | analog optical switches and a magnetic wrist rest. | A3, A4, D6, H1 |
| [steelseries-apex-pro.json](steelseries-apex-pro.json) | SteelSeries Apex Pro | Hall-effect switches, an OLED panel, a roller and a magnetic wrist rest. | A3, A4, D6 |
| [logitech-g13.json](logitech-g13.json) | Logitech G13 gameboard | a one-handed keypad with a thumb joystick, an LCD and a palm rest. | H1, J2 |
| [razer-tartarus-v2.json](razer-tartarus-v2.json) | Razer Tartarus V2 | a one-handed keypad with a thumb d-pad, a scroll wheel and an adjustable palm rest. | H1, J2 |
| [art-lebedev-optimus-maximus.json](art-lebedev-optimus-maximus.json) | Art. Lebedev Optimus Maximus | every key is a 48 x 48 pixel OLED screen under a clear cap. | D2, E2, G4 |
| [logitech-g19.json](logitech-g19.json) | Logitech G19 | a colour LCD on a panel that folds up from the back of the case. | A1, A3, A4, H2 |
| [asus-rog-claymore-ii.json](asus-rog-claymore-ii.json) | ASUS ROG Claymore II | a numpad that detaches and attaches on either side, and a magnetic wrist rest. | A1, A3, G2 |
| [mountain-everest-max.json](mountain-everest-max.json) | Mountain Everest Max | a modular TKL with a numpad module whose top keys have displays and a media dock with a dial and a screen. | A1, A3, D2, H2, H3 |
| [logitech-craft.json](logitech-craft.json) | Logitech Craft | a large dial ('crown') at the top-left corner of a chiclet board. | H1 |
| [cherry-g84-4400-trackball.json](cherry-g84-4400-trackball.json) | Cherry G84-4400 (trackball keyboard) | a compact board with a trackball and mouse buttons. | H3 |
| [logitech-k400-plus.json](logitech-k400-plus.json) | Logitech K400 Plus | a touchpad beside the keys, given a size in u. | H3 |
| [lenovo-trackpoint-keyboard-ii.json](lenovo-trackpoint-keyboard-ii.json) | Lenovo ThinkPad TrackPoint Keyboard II | TrackPoint and three buttons on a stand-alone board. | H3 |
| [logitech-dinovo-edge.json](logitech-dinovo-edge.json) | Logitech diNovo Edge | a round touch disc and a touch volume strip. | H1 |
| [corsair-k70-rgb-pro.json](corsair-k70-rgb-pro.json) | Corsair K70 RGB Pro | a volume roller and media keys: draft-expressible. | baseline |

### Special purpose (6)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [stenograph-luminex-ii.json](stenograph-luminex-ii.json) | Stenograph Luminex II (steno writer) | a steno writer: chord rows of steno keys on a machine on a tripod, with a tilting screen. | A1, A4, F2, H2, J1, J3 |
| [stenokeyboards-uni-v4.json](stenokeyboards-uni-v4.json) | StenoKeyboards Uni v4 | a small unibody steno board. | F2, J3 |
| [preh-mci-128.json](preh-mci-128.json) | Preh MCI 128 (POS keyboard) | a point-of-sale grid of relegendable keys with a card reader and a key lock. | C4, E2, G3, H1, I4 |
| [roll-up-silicone.json](roll-up-silicone.json) | Roll-up silicone keyboard (generic, many brands) | a rollable silicone sheet with moulded keys. | E2, E3, I2, I3 |
| [dell-kb216.json](dell-kb216.json) | Dell KB216 (office membrane) | the cheap office rubber-dome baseline. | baseline |
| [blackberry-key2.json](blackberry-key2.json) | BlackBerry KEY2 (phone keyboard) | a tiny handheld keyboard whose key surface is also a touchpad; keys separated by metal frets. | C4, H3, J1 |

### Apple: every keyboard design (53)

| File | Keyboard | Stresses | Draft gaps |
|---|---|---|---|
| [apple-macbook-pro-14-2021.json](apple-macbook-pro-14-2021.json) | Apple MacBook Pro 14-inch (2021) | a laptop: keyboard deck and hinged lid with the screen, Touch ID in the top-right key, half-height arrows, a large touchpad. | A3, A4, D4, G2, H2, J1 |
| [apple-macbook-pro-2016-touch-bar.json](apple-macbook-pro-2016-touch-bar.json) | Apple MacBook Pro 13-inch with Touch Bar (2016) | butterfly switches, a Touch Bar instead of F-keys, Touch ID at its right end. | A3, A4, D4, D5, J1 |
| [apple-magic-keyboard-touch-id-numpad.json](apple-magic-keyboard-touch-id-numpad.json) | Apple Magic Keyboard with Touch ID and Numeric Keypad | a chiclet full-size board with a fingerprint key and a wedge-shaped aluminium case. | D4, I1 |
| [apple-magic-keyboard-ipad-pro.json](apple-magic-keyboard-ipad-pro.json) | Apple Magic Keyboard for iPad Pro | a keyboard deck, a hinged back panel the iPad floats on by magnets, and a touchpad. | A1, A3, A4, J1 |
| [apple-extended-keyboard-ii.json](apple-extended-keyboard-ii.json) | Apple Extended Keyboard II | a power key centred above the F-row; adjustable rear feet. | baseline |
| [apple-ii-plus.json](apple-ii-plus.json) | Apple II / II+ (built-in keyboard) | the computer's own case; upper-case legends, RESET and REPT keys, only left and right arrows. | G3, I4, J1 |
| [apple-iie.json](apple-iie.json) | Apple IIe (built-in keyboard) | Open Apple and Solid Apple modifier keys with pictogram legends, four arrows in one row, the computer in the case. | F5, G3, I4, J1 |
| [apple-iie-platinum.json](apple-iie-platinum.json) | Apple IIe Platinum (built-in keyboard with keypad) | the IIe keyboard with a numeric keypad added in the same case. | G3, I4, J1 |
| [apple-iic.json](apple-iic.json) | Apple IIc (built-in keyboard) | a compact computer-in-keyboard with switches beside the keys, one of which changes the keyboard layout (QWERTY or Dvorak) though the caps stay QWERTY. | H1, I4, J1 |
| [apple-iigs.json](apple-iigs.json) | Apple IIgs keyboard | a separate keyboard on the Apple Desktop Bus with a keypad and Apple-pictogram modifiers. | F5, R1 |
| [apple-iii.json](apple-iii.json) | Apple III (built-in keyboard) | the computer's case with a keypad beside the keys. | G3, I4, J1 |
| [apple-lisa.json](apple-lisa.json) | Apple Lisa keyboard | a separate keyboard with a keypad and a pull-out reference card in a slide under the keys. | A1, A3, A4 |
| [apple-macintosh-m0110.json](apple-macintosh-m0110.json) | Apple Macintosh keyboard M0110 (128K/512K) | no arrows, no F-keys, no Esc or Control; cloverleaf command pictogram; a coiled modular (RJ) cord. | F5, G3 |
| [apple-macintosh-numeric-keypad-m0120.json](apple-macintosh-numeric-keypad-m0120.json) | Apple Macintosh Numeric Keypad M0120 | a stand-alone keypad with arrow keys that sits between the Mac and the M0110: one cable in, one keyboard cable passed through. | R1 |
| [apple-macintosh-plus-m0110a.json](apple-macintosh-plus-m0110a.json) | Apple Macintosh Plus keyboard M0110A | the M0110 grown to include a keypad and arrow keys in one case. | G3 |
| [apple-desktop-bus-keyboard-m0116.json](apple-desktop-bus-keyboard-m0116.json) | Apple Desktop Bus Keyboard M0116 | a power key with a triangle pictogram, no F-row, a keypad, and two ADB ports (one to the Mac, one to chain a mouse). | F5, R1 |
| [apple-keyboard-m0118-iso.json](apple-keyboard-m0118-iso.json) | Apple Keyboard M0118 (ISO, international) | the international ISO version of the ADB keyboard: ISO Return and the extra key beside a short left Shift. | R1 |
| [apple-extended-keyboard-m0115.json](apple-extended-keyboard-m0115.json) | Apple Extended Keyboard M0115 | a full-size ADB board with F1-F15 and an ADB port on each side. | G1, R1 |
| [apple-adjustable-keyboard-m1242.json](apple-adjustable-keyboard-m1242.json) | Apple Adjustable Keyboard M1242 | two halves on a hinge that opens to an angle, raised by adjustable feet, a separate keypad, detachable palm rests. | A1, A2, A3, A4, R4 |
| [apple-appledesign-keyboard-m2980.json](apple-appledesign-keyboard-m2980.json) | AppleDesign Keyboard M2980 | an ADB board with an F-row and a power key. | F5 |
| [apple-usb-keyboard-m2452.json](apple-usb-keyboard-m2452.json) | Apple USB Keyboard M2452 (iMac G3) | a translucent coloured case and small F-keys. | G2, R7 |
| [apple-pro-keyboard-m7803.json](apple-pro-keyboard-m7803.json) | Apple Pro Keyboard M7803 | black keys inside a clear acrylic shell, F13-F15 and volume/eject keys above the keypad. | G1 |
| [apple-keyboard-a1048.json](apple-keyboard-a1048.json) | Apple Keyboard A1048 (white, clear shell) | white keys in a clear shell, with USB hub ports. | R1 |
| [apple-keyboard-a1243-sv.json](apple-keyboard-a1243-sv.json) | Apple Keyboard with Numeric Keypad A1243 (aluminium), Swedish | aluminium wedge, chiclet keys in a frame, F1-F19, two USB hub ports, Swedish ISO keys. | G1, G4, R1, R2 |
| [apple-keyboard-a1242.json](apple-keyboard-a1242.json) | Apple Keyboard A1242 (aluminium, compact, wired) | the compact aluminium layout with fn at the bottom-left. | R3 |
| [apple-wireless-keyboard-a1016.json](apple-wireless-keyboard-a1016.json) | Apple Wireless Keyboard A1016 (white) | a Bluetooth white-and-clear full-size board. | baseline |
| [apple-wireless-keyboard-a1255-sv.json](apple-wireless-keyboard-a1255-sv.json) | Apple Wireless Keyboard A1255 (3 x AA), Swedish | a thin aluminium wedge ending in a battery tube, a power button on the side, the Apple bottom row, Swedish ISO keys. | G4, H3, R2, R3, R7 |
| [apple-wireless-keyboard-a1314.json](apple-wireless-keyboard-a1314.json) | Apple Wireless Keyboard A1314 (2 x AA) | the A1255 design with a shorter battery tube and new F-key pictograms. | R3, R7 |
| [apple-magic-keyboard-a1644-sv.json](apple-magic-keyboard-a1644-sv.json) | Apple Magic Keyboard A1644, Swedish | a low flat wedge with no tube, larger scissor keys, a Lightning port, Swedish ISO keys; internals from iFixit's teardown (the 1.6 mm scissor). | G4, R1, R2, R3, R5 |
| [apple-magic-keyboard-numpad-a1843.json](apple-magic-keyboard-numpad-a1843.json) | Apple Magic Keyboard with Numeric Keypad A1843 | the full-size Magic Keyboard: nav cluster with fn, keypad, Lightning. | R1 |
| [apple-magic-keyboard-touch-id-a2449-sv.json](apple-magic-keyboard-touch-id-a2449-sv.json) | Apple Magic Keyboard with Touch ID A2449 (iMac colours), Swedish | a Touch ID key at the top right, a globe pictogram on fn, a colour-matched case, half-height arrows in an inverted T, Swedish ISO keys. | D4, F5, G2, G4, R1, R2, R3 |
| [apple-powerbook-100.json](apple-powerbook-100.json) | Apple PowerBook 100 | a small laptop whose keys sit at the back with a trackball centred in the palm rest in front. | A3, A4, H2, J1 |
| [apple-powerbook-140-170.json](apple-powerbook-140-170.json) | Apple PowerBook 140 / 170 | the same keys-back, trackball-front deck in a larger case. | A3, A4, H2, J1 |
| [apple-powerbook-duo.json](apple-powerbook-duo.json) | Apple PowerBook Duo | keys smaller than full pitch, a small trackball, a dock connector at the back. | A3, A4, H2, J1, R8 |
| [apple-powerbook-500.json](apple-powerbook-500.json) | Apple PowerBook 500 series | the first trackpad, centred in the palm rest, and a full F-row. | A3, A4, H2, J1 |
| [apple-powerbook-g3-wallstreet-pismo.json](apple-powerbook-g3-wallstreet-pismo.json) | Apple PowerBook G3 Wallstreet / Pismo | a keyboard that lifts out by tabs to reach the inside, half-height F-keys, a trackpad. | A3, A4, G2, H2, J1 |
| [apple-ibook-clamshell.json](apple-ibook-clamshell.json) | Apple iBook (clamshell) | a rounded translucent clamshell with a carry handle. | A3, A4, H2, I1, J1, R7 |
| [apple-powerbook-g4-titanium.json](apple-powerbook-g4-titanium.json) | Apple PowerBook G4 Titanium | a titanium case. | A3, A4, H2, J1 |
| [apple-powerbook-g4-aluminium.json](apple-powerbook-g4-aluminium.json) | Apple PowerBook G4 Aluminium (backlit) | an aluminium case and backlit keys. | A3, A4, H2, J1 |
| [apple-ibook-g4.json](apple-ibook-g4.json) | Apple iBook G4 | white polycarbonate case and white keys. | A3, A4, H2, J1 |
| [apple-macbook-polycarbonate.json](apple-macbook-polycarbonate.json) | Apple MacBook (polycarbonate, 2006) | Apple's first chiclet keys, each in its own hole in the top case. | A3, A4, H2, J1 |
| [apple-macbook-air-2008.json](apple-macbook-air-2008.json) | Apple MacBook Air (2008) | a backlit chiclet keyboard and a flip-down door over the ports. | A1, A3, A4, H2, J1 |
| [apple-macbook-air-2010.json](apple-macbook-air-2010.json) | Apple MacBook Air (2010) | the tapered wedge Air: chiclet keys, no backlight at launch. | A3, A4, H2, I1, J1 |
| [apple-macbook-pro-unibody-sv.json](apple-macbook-pro-unibody-sv.json) | Apple MacBook Pro unibody (2008-2015), Swedish | black chiclet keys in an aluminium unibody, backlit, half-height F-row and arrows, a glass trackpad, Swedish ISO keys. | A3, A4, G2, G4, H2, J1, R2, R3 |
| [apple-macbook-12-2015.json](apple-macbook-12-2015.json) | Apple MacBook 12-inch (2015) | the first butterfly switches, keys nearly edge to edge, full-height left/right and half-height up/down arrows. | A3, A4, D5, H2, J1, R5 |
| [apple-macbook-pro-16-2019.json](apple-macbook-pro-16-2019.json) | Apple MacBook Pro 16-inch (2019) | scissor keys back, a physical Esc key beside the Touch Bar, a separate Touch ID key, half-height arrows in an inverted T. | A3, A4, D4, G2, H1, H2, J1 |
| [apple-macbook-air-m1-2020.json](apple-macbook-air-m1-2020.json) | Apple MacBook Air M1 (2020) | half-height F-row with Spotlight, Dictation and Do Not Disturb keys, Touch ID at its end, globe on fn. | A3, A4, D4, F5, G2, H2, J1 |
| [apple-macbook-air-m2-2022-sv.json](apple-macbook-air-m2-2022-sv.json) | Apple MacBook Air M2 (2022), Swedish | a full-height function row ending in Touch ID, a flat (not wedge) case, Swedish ISO keys. | A3, A4, D4, F5, G4, H2, J1, R2, R3 |
| [apple-smart-keyboard.json](apple-smart-keyboard.json) | Apple Smart Keyboard (iPad Pro, 2015) | keys sealed under one woven fabric cover, a cover that folds into a stand, magnetic Smart Connector contacts. | A1, A3, A4, E2, I3, J1, R1, R6 |
| [apple-smart-keyboard-folio.json](apple-smart-keyboard-folio.json) | Apple Smart Keyboard Folio | the fabric-covered keys in a folio that also covers the iPad's back. | A1, A3, A4, E2, I3, J1, R1, R6 |
| [apple-magic-keyboard-ipad-pro-m4-2024.json](apple-magic-keyboard-ipad-pro-m4-2024.json) | Apple Magic Keyboard for iPad Pro (M4, 2024) | an aluminium palm rest, a 14-key function row and a larger haptic trackpad on a floating-cantilever cover. | A1, A3, A4, J1, R1 |
| [apple-magic-keyboard-folio.json](apple-magic-keyboard-folio.json) | Apple Magic Keyboard Folio (iPad 10th generation) | two pieces: a keyboard with a function row that detaches magnetically from a back panel with a kickstand. | A1, A3, A4, J1, R1 |
| [apple-newton-keyboard.json](apple-newton-keyboard.json) | Apple Newton Keyboard | a small travel keyboard for the MessagePad with keys below full pitch. | R8 |

## How often each gap occurs

A1 20, A2 11, A3 41, A4 40, B1 7, B2 1, B3 12, B4 1, C1 3, C2 0, C3 2, C4 4, D1 4, D2 3, D3 2, D4 7, D5 3, D6 4, E1 1, E2 13, E3 4, F1 8, F2 9, F3 6, F4 1, F5 9, G1 14, G2 20, G3 20, G4 14, H1 16, H2 26, H3 12, I1 11, I2 4, I3 5, I4 12, I5 1, J1 43, J2 6, J3 7, J4 4, R1 14, R2 6, R3 7, R4 1, R5 2, R6 2, R7 4, R8 2
