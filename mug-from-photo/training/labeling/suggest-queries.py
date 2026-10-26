"""DeepSeek (v4.1 flash) writes the search queries for finding more mug photos: wide and
varied, across mug types, materials, settings, views and languages, and the Moomin mugs
in particular. Stored with the model and cost in ../photo-queries.json (in git); the
collectors (collect-openverse.py) search with them. DeepSeek only chooses what to search
for: licences and links always come from the search APIs, never from a model.

    mug-from-photo/training/.venv/bin/python mug-from-photo/training/labeling/suggest-queries.py
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from deepseek import answer_json, ask

OUT = Path(__file__).resolve().parents[1] / "photo-queries.json"
QUESTION = """We train a small model that cuts one mug out of an everyday photo, to rebuild the mug in 3D.
We need many varied, real photographs of mugs from openly licensed image search (Flickr, Wikimedia Commons, museums).
Write 80 short search queries that together find very different photos: ceramic, porcelain, enamel, stoneware, glass,
metal and travel mugs; plain, striped, patterned, printed and hand-painted ones; Moomin mugs (Arabia, Muumi, Mumin);
on tables, desks, shelves, in kitchens, cafes, hands, outdoors, product shots on white; side views and slightly from
above; in English, Swedish, Finnish, German, French, Spanish, Italian, Dutch, Japanese and Polish. Avoid queries that
mostly find cups with saucers, drawings, logos or people. Answer with one JSON object: {"queries": ["...", ...]}"""


def main():
    text, steps, cost = ask(QUESTION, None, "suggest photo search queries")
    queries = (answer_json(text) or {}).get("queries") or []
    queries = sorted({q.strip() for q in queries if isinstance(q, str) and q.strip()})
    OUT.write_text(json.dumps({"made_by": "opencode-go/deepseek-v4.1-flash", "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "cost_usd": round(cost, 6), "queries": queries}, indent=1, ensure_ascii=False) + "\n")
    print(len(queries), "queries ->", OUT)


if __name__ == "__main__":
    main()
