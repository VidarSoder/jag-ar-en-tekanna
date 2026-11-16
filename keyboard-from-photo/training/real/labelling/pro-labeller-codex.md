# This run is through Codex CLI

The brief below was written for Claude Code. This run is OpenAI's model through Codex CLI (`codex exec`), on the
owner's ChatGPT plan, the only labeller since 2026-11-15 (`run-codex-on-pro.sh`; the line above this brief names the
model you run as; Claude Code may label on the same desk at the same time, see step 5 of the brief). The bar and every rule below are unchanged, apart from these points:

- In each record, `reviewer` is exactly `<the model id you run as> (Codex CLI, by eye)`, e.g.
  `gpt-6-astra (Codex CLI, by eye)`, so these reviews can be told apart and audited.
- The owner (2026-11-15) allowed the photos, sheets and masks to be seen by this model through the ChatGPT plan. That
  is the only change to "never sent to any outside service". Web research is still text only, and nothing is
  committed or published.
- Wherever the brief says Claude Code, read this run. No model calls other than this run and SAM 3 (local). No
  sub-agents (`spawn_agent`), no image generation.
- The runner records this run's tokens in the ledger when the run ends. Never record them yourself.
- **No commits and no `verify-history`** in this run: skip the brief's commit step (the Claude runs commit; the ledger
  entries the runner writes are carried by their next commit). Still run `tokenledger verify` at the end.
- Look at each image with `view_image` (detail `original` for the edge zooms), one sheet or zoom at a time, as the
  brief asks. If you cannot see an image, stop and add no record: a review without looking is worse than none.
- If the plan's usage limit stops you part way, the records you added stay; the next run carries on from them.

Where models went wrong in the exam (`codex-exam.py`, 2026-11-15: six photos Claude had reviewed), as Claude judges:
- **Whole or cut off:** a board with every key in the frame and its outline in all but where it touches the frame's
  edge is kept (`crop` "slight"); drop it as not whole only when keys or a real part of the case are outside. A
  split board's two halves are one board, the far one soft or not.
- **Profile:** `sa`, `dsa`, `xda`, `kat`, `mt3` only when the source names the set or the shape is plain from the
  side. Blank caps seen from straight above, and a vintage computer's own caps, stay uncertain.
- **accentCap:** a cap in the modifiers' colour (a red Esc beside red modifiers) is a modifier; an accent is a third
  colour. None is `{"value": null, "status": "confirmed"}`.
- **Masks:** never accept an auto mask from the overview: on the exam, accepted auto masks were 12-15 px off where
  the auto mask had cut two knobs out, taken the case's front away with the cable, or kept one half of a split board.
  Look at every edge zoom, and check the whole board is in, every half and block.
- **Shop images:** a board cut out on a flat white or black ground with no grain or shadow is a shop cut-out: drop.

---

