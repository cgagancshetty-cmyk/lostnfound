"""Tests for the pretrained-model code paths.

* A fake CLIP model checks the zero-shot category suggestion logic and the
  "zero-effort" found-report flow without downloading anything.
* test_real_models_if_available runs the REAL Sentence-Transformer when it
  is installed and cached (skipped otherwise, e.g. offline CI).
"""
import numpy as np
import pytest

from findit.ai import image_processing, text_processing
from findit.ai.image_processing import ZERO_SHOT_LABELS
from findit.demo_data import draw_item, seed_demo
from findit.models import FoundItem, LostItem, Match, User
from tests.conftest import found_form, login, make_user, photo_file


class FakeClip:
    """Pretends every image looks like 'a water bottle'."""
    dim = len(ZERO_SHOT_LABELS)

    def encode(self, items, **kwargs):
        out = []
        for item in items:
            v = np.zeros(self.dim, dtype=np.float32)
            if isinstance(item, str):
                v[[p for p, _ in ZERO_SHOT_LABELS].index(item.replace("a photo of ", ""))] = 1.0
            else:
                v[[p for p, _ in ZERO_SHOT_LABELS].index("a water bottle")] = 0.9
                v[[p for p, _ in ZERO_SHOT_LABELS].index("a steel flask or sipper bottle")] = 0.4
                v[[p for p, _ in ZERO_SHOT_LABELS].index("a smartphone")] = 0.1
            out.append(v / np.linalg.norm(v))
        return np.vstack(out)


@pytest.fixture
def fake_clip():
    enc = image_processing.ImageEncoder("clip-ViT-B-32", enabled=True)
    enc._load_attempted = True
    enc._model = FakeClip()
    enc._label_vecs = enc._model.encode([f"a photo of {p}" for p, _ in ZERO_SHOT_LABELS])
    previous = image_processing.get_image_encoder()
    image_processing.set_image_encoder(enc)
    yield enc
    image_processing.set_image_encoder(previous)


def test_zero_shot_category_suggestion(fake_clip):
    suggestions = fake_clip.suggest_categories(draw_item("bottle"))
    cat, conf, prompt = suggestions[0]
    assert cat == "water_bottle" and conf > 0.9 and prompt == "a water bottle"
    assert len(suggestions) == 3
    assert fake_clip.backend == "clip" and fake_clip.model_id == "clip:clip-ViT-B-32"


def test_zero_effort_found_report_uses_ai_category(app, client, fake_clip):
    make_user("finder@college.edu")
    login(client, "finder@college.edu")
    r = client.post("/api/analyze-image", data={"photo": photo_file("bottle")}, content_type="multipart/form-data")
    body = r.get_json()
    assert body["category"] == "water_bottle" and body["category_label"] == "Water Bottle"
    assert body["description"] == "Blue water bottle."
    client.post("/found/new", data=found_form(category="", item_name="", colour="", description="",
                                              photo=photo_file("bottle")), content_type="multipart/form-data")
    found = FoundItem.query.one()
    assert found.category == "water_bottle" and found.ai_suggested_category == "water_bottle"
    assert found.item_name == "Water Bottle" and found.colour == "blue"
    assert found.image_embedding_model == "clip:clip-ViT-B-32"


def test_seed_demo_creates_expected_matches(app):
    seed_demo(verbose=False)
    assert User.query.count() == 4 and LostItem.query.count() == 5 and FoundItem.query.count() == 4
    pairs = {(m.lost_item.item_name, m.found_item.item_name): m.level for m in Match.query.all()}
    assert pairs[("Wireless earbuds", "Bluetooth earphones")] == "high"
    assert pairs[("Scientific calculator", "Calculator")] == "high"
    assert pairs[("Steel water bottle", "Water bottle")] in ("high", "possible")
    # unmatched lost items stay active with a community alert
    id_card = LostItem.query.filter_by(item_name="Student ID card").one()
    assert id_card.status == "active" and id_card.alert.is_active
    seed_demo(verbose=False)                      # idempotent
    assert LostItem.query.count() == 5


def test_real_models_if_available():
    pytest.importorskip("sentence_transformers")
    enc = text_processing.TextEncoder(enabled=True)
    if not enc.is_semantic:
        pytest.skip(f"Text model not available offline: {enc.load_error}")
    sims, backend = enc.similarities("Black wireless earbuds inside a small charging case.",
                                     ["Black Bluetooth earphones with a storage box.",
                                      "Blue steel water bottle with dents."])
    assert backend == "semantic" and sims[0] > sims[1] + 0.2
