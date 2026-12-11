"""Run the AI matching engine on sample data — no web server or database.

    python scripts/demo_matching.py              # uses pretrained models if available
    python scripts/demo_matching.py --fallback   # force the TF-IDF / handcrafted fallback

Prints, for every lost item, the found items ranked by similarity score with
the component scores and the explanation. Useful for demos and for checking
the effect of different weights.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from findit.ai import image_processing, text_processing  # noqa: E402
from findit.ai.matching_engine import ItemFeatures, LocationInfo, MatchConfig, MatchingEngine  # noqa: E402
from findit.demo_data import draw_item  # noqa: E402
from findit.models import CATEGORY_LABELS  # noqa: E402
from findit.seed import DEFAULT_LOCATIONS  # noqa: E402

LOCATIONS = {name: LocationInfo(name, zone, x, y) for name, zone, x, y, _ in DEFAULT_LOCATIONS}


def to_features(entry, kind, now, image_encoder):
    image_vec = None
    if entry.get("photo"):
        image_vec = image_encoder.embed(draw_item(*entry["photo"]))
    text = text_processing.build_search_text(entry["title"], CATEGORY_LABELS.get(entry["category"], ""),
                                             entry.get("colour", ""), "", entry["text"])
    return ItemFeatures(report_id=entry["id"], kind=kind, text=text, category=entry["category"],
                        colour=entry.get("colour"), location=LOCATIONS.get(entry["location"]),
                        event_time=now - timedelta(hours=entry["hours_ago"]),
                        image_embedding=image_vec, image_embedding_model=image_encoder.model_id if image_vec is not None else None,
                        title=entry["title"],
                        ocr_text=entry.get("ocr_text", ""), private_text=entry.get("owner", ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fallback", action="store_true", help="do not load pretrained models")
    parser.add_argument("--data", default=os.path.join(ROOT, "sample_data", "sample_reports.json"))
    args = parser.parse_args()

    enabled = not args.fallback
    text_enc = text_processing.TextEncoder(enabled=enabled)
    image_enc = image_processing.ImageEncoder(enabled=enabled)
    engine = MatchingEngine(MatchConfig(), text_encoder=text_enc, image_encoder=image_enc)
    print(f"Text backend : {text_enc.backend_label}")
    print(f"Image backend: {image_enc.backend_label}\n")

    with open(args.data, encoding="utf-8") as fh:
        data = json.load(fh)
    now = datetime.now()
    found = [to_features(f, "found", now, image_enc) for f in data["found"]]
    titles = {f.report_id: f.title for f in found}

    for entry in data["lost"]:
        query = to_features(entry, "lost", now, image_enc)
        print(f"LOST #{query.report_id}: {query.title}  ({entry['location']})")
        for r in engine.match(query, found):
            comps = "  ".join(f"{k}={'—' if v is None else f'{v:.2f}'}" for k, v in r.components.items())
            print(f"   {r.score:5.1f}%  {r.level:<8}  FOUND #{r.found_id} {titles[r.found_id]:<22} {comps}")
        best = engine.match(query, found)[0]
        if best.level != "low":
            for reason in best.reasons:
                mark = "+" if reason["positive"] else ("·" if reason["positive"] is None else "-")
                print(f"            {mark} {reason['text']}")
        else:
            print("            No match above the threshold: report stays ACTIVE with a community alert.")
        print()


if __name__ == "__main__":
    main()
