"""Rehearse with REAL photos: see how FindIT's image model scores them.

Put your photos in one folder, named so that photos of the same object share
the part before the first underscore, e.g.

    bottle_1.jpg  bottle_2.jpg  earbuds_1.jpg  earbuds_2.jpg  wallet_1.jpg

then run:

    python scripts/photo_similarity.py path\\to\\folder

It prints the CLIP category suggestion and colour for every photo, and the
image similarity (0-100%, after rescaling) for every pair, separating
"same object" pairs from "different object" pairs. If some different-object
pairs score as high as same-object pairs, raise the image floor in
findit/ai/image_processing.py (RESCALE["clip"]) or lower the image weight in
Admin -> Settings.
"""
import itertools
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from findit.ai import image_processing  # noqa: E402
from findit.ai.image_processing import cosine, detect_dominant_colour, rescale  # noqa: E402


def main():
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        print(__doc__)
        sys.exit(1)
    folder = sys.argv[1]
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")))
    if len(files) < 2:
        sys.exit("Need at least two photos.")
    enc = image_processing.ImageEncoder()
    print(f"Image model: {enc.backend_label}\n")
    vecs = {}
    for f in files:
        img = image_processing.open_image(os.path.join(folder, f))
        vecs[f] = enc.embed(img)
        guess = enc.suggest_categories(img, top_k=2)
        guess_txt = ", ".join(f"{c} {p:.0%}" for c, p, _ in guess) or "n/a (fallback model)"
        print(f"{f:<28} colour={detect_dominant_colour(img) or '?':<11} category: {guess_txt}")

    backend = enc.model_id.split(":")[0]
    same, diff = [], []
    for a, b in itertools.combinations(files, 2):
        raw = cosine(vecs[a], vecs[b])
        row = (rescale(raw, backend), raw, a, b)
        (same if a.split("_")[0] == b.split("_")[0] else diff).append(row)
    for title, rows in (("SAME object", same), ("DIFFERENT objects", diff)):
        print(f"\n{title} pairs (scaled score, raw cosine):")
        for scaled, raw, a, b in sorted(rows, reverse=True):
            print(f"   {scaled:6.0%}  ({raw:.2f})  {a}  <->  {b}")
    if same and diff:
        worst_same = min(r[0] for r in same)
        best_diff = max(r[0] for r in diff)
        verdict = "OK - same-object pairs always score higher." if worst_same > best_diff else \
            "Overlap - some different objects look as similar as the same object. Text/colour/location will decide."
        print(f"\nLowest same-object score {worst_same:.0%}, highest different-object score {best_diff:.0%}: {verdict}")


if __name__ == "__main__":
    main()
