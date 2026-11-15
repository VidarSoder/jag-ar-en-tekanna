# This run is through Codex CLI

The brief below was written for Claude Code. This run is OpenAI's model through Codex CLI (`codex exec`), on the
owner's ChatGPT plan, the only labeller since 2026-11-15 (`run-codex-on-pro.sh`; the line above this brief names the
model you run as). The bar and every rule below are unchanged, apart from these points:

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

---

