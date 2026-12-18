"""Tests for the pretrained-model code paths.

* A fake CLIP model checks the zero-shot category suggestion logic and the
  "zero-effort" found-report flow without downloading anything.
* test_real_models_if_available runs the REAL Sentence-Transformer when it
  is installed and cached (skipped otherwise, e.g. offline CI).
"""
import numpy as np
import pytest

from PIL import Image

from findit.ai import attributes, image_processing, text_processing
from findit.ai.image_processing import ZERO_SHOT_LABELS
from findit.demo_data import draw_item, seed_demo
from findit.models import FoundItem, LostItem, Match, User
from tests.conftest import found_form, login, lost_form, make_user, photo_file


class FakeClip:
    """Pretends every image looks like 'a water bottle'."""
    dim = len(ZERO_SHOT_LABELS)

    def encode(self, items, **kwargs):
        out = []
        for item in items:
            v = np.zeros(self.dim, dtype=np.float32)
            prompts = [p for p, _ in ZERO_SHOT_LABELS]
            if isinstance(item, str) and item.replace("a photo of ", "") in prompts:
                v[prompts.index(item.replace("a photo of ", ""))] = 1.0
            elif isinstance(item, str):
                v[:] = 1.0      # any other sentence (hidden-detail prompts): no preference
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
    assert body["description"] == "Blue water bottle, tall and slim."     # shape from the outline
    client.post("/found/new", data=found_form(category="", item_name="", colour="", description="",
                                              photo=photo_file("bottle")), content_type="multipart/form-data")
    found = FoundItem.query.one()
    assert found.category == "water_bottle" and found.ai_suggested_category == "water_bottle"
    assert found.item_name == "Water Bottle" and found.colour == "blue"
    assert found.image_embedding_model == "clip:clip-ViT-B-32"


def test_lost_report_with_only_a_photo(app, client, fake_clip):
    """Zero-effort lost report: photo + place + time, everything else by the AI."""
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    r = client.post("/lost/new", data=lost_form(category="", item_name="", colour="", description="", brand="",
                                                identifying_marks="", photo=photo_file("bottle")),
                    content_type="multipart/form-data", follow_redirects=True)
    assert r.status_code == 200
    lost = LostItem.query.one()
    assert lost.category == "water_bottle" and lost.item_name == "Water Bottle" and lost.colour == "blue"
    assert lost.description == "Blue water bottle, tall and slim."
    # the student's own words always win over the AI
    client.post("/lost/new", data=lost_form(category="", item_name="My Milton bottle", colour="", brand="",
                                            description="Blue Milton bottle with a dent", identifying_marks="",
                                            photo=photo_file("bottle")), content_type="multipart/form-data")
    mine = LostItem.query.filter_by(item_name="My Milton bottle").one()
    assert mine.description == "Blue Milton bottle with a dent" and mine.category == "water_bottle"
    # without a photo, the student has to say what it is
    r = client.post("/lost/new", data=lost_form(category="", item_name="", description="lost it"),
                    content_type="multipart/form-data")
    assert b"add a photo" in r.data and LostItem.query.count() == 2


def test_attribute_detection_and_wording():
    class Space:   # every sentence gets its own direction, like FakeTextSpace in test_verification
        def __init__(self):
            self.sentences = [f"a photo of {s}" for _n, _p, opts in attributes.ATTRIBUTES["water_bottle"][1]
                              for _l, s in opts]

        def encode(self, texts):
            return np.eye(len(self.sentences), dtype=np.float32)[[self.sentences.index(t) for t in texts]]

    space = Space()
    photo = np.full(len(space.sentences), 0.01, dtype=np.float32)
    for sentence in ("a photo of a stainless steel water bottle", "a photo of a water bottle with a flip-top lid"):
        photo[space.sentences.index(sentence)] = 0.2
    found = attributes.detect(photo / np.linalg.norm(photo), "water_bottle", space.encode)
    assert [(a["name"], a["value"]) for a in found] == [("material", "stainless steel"),
                                                        ("lid", "with a flip-top lid")]
    assert attributes.describe("water_bottle", "blue", found) == \
        "Blue stainless steel water bottle, with a flip-top lid"
    bag = [{"name": "type", "value": "backpack", "placement": "noun"}]
    assert attributes.describe("bag", "multicolour", bag) == "Multicoloured backpack"
    assert attributes.detect(None, "water_bottle", space.encode) == []
    # colour: CLIP's answer is used only when it is sure
    names = attributes.COLOUR_NAMES
    sentences = [f"a photo of a {c} water bottle" for c in names]
    encode = lambda texts: np.eye(len(names), dtype=np.float32)[[sentences.index(t) for t in texts]]
    sure = np.full(len(names), 0.01, dtype=np.float32)
    sure[names.index("black")] = 0.2
    assert attributes.clip_colour(sure / np.linalg.norm(sure), "water_bottle", encode) == "black"
    assert attributes.clip_colour(np.ones(len(names), dtype=np.float32) / len(names) ** 0.5,
                                  "water_bottle", encode) is None
    assert attributes.clip_colour(None, "water_bottle", encode) is None
    # less sure: CLIP may only choose between neutral colours (black/grey/silver/white)
    headphones = {"black": 0.44, "beige": 0.125, "brown": 0.11, "grey": 0.08}
    assert attributes.choose_colour(headphones, pixel_colour="grey") == "black"      # shading: black looked grey
    assert attributes.choose_colour(headphones, pixel_colour="blue") is None         # pixels saw a real colour
    assert attributes.choose_colour({"purple": 0.39, "black": 0.16}, "black") is None   # laptop on purple: keep black
    assert attributes.choose_colour({"black": 0.40, "grey": 0.30}, "grey") is None       # not twice as sure
    assert attributes.choose_colour({"blue": 0.6, "grey": 0.2}, "grey") == "blue"        # >= 50 %: always
    assert attributes.choose_colour({}, "grey") is None
    # shape from the outline: a tall blue bar on a white background
    img = Image.new("RGB", (120, 120), "white")
    img.paste((30, 60, 200), (50, 10, 70, 110))
    assert attributes.outline_shape(img, "water_bottle")["value"] == "tall and slim"
    assert attributes.outline_shape(img, "keys") is None
    assert attributes.outline_shape(Image.new("RGB", (120, 120), "white"), "water_bottle") is None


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


class UnsureClip(FakeClip):
    """Spreads the probability over several prompts -> low confidence."""
    def encode(self, items, **kwargs):
        if isinstance(items[0], str):
            return super().encode(items)
        v = np.ones(self.dim, dtype=np.float32)
        return (v / np.linalg.norm(v)).reshape(1, -1)


def test_low_confidence_category_is_not_auto_filled(client, fake_clip):
    fake_clip._model = UnsureClip()
    make_user("finder@college.edu")
    login(client, "finder@college.edu")
    body = client.post("/api/analyze-image", data={"photo": photo_file("bottle")},
                       content_type="multipart/form-data").get_json()
    assert body["category"] is None and body["uncertain"] is True
    assert len(body["alternatives"]) == 3
    client.post("/found/new", data=found_form(category="", item_name="", colour="", description="",
                                              photo=photo_file("bottle")), content_type="multipart/form-data")
    assert FoundItem.query.one().category == "other"          # an unsure guess is never saved as fact


def test_secret_key_generated_and_reused(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, "INSTANCE_DIR", tmp_path)
    monkeypatch.delenv("SECRET_KEY", raising=False)
    first = config._secret_key()
    assert len(first) == 64 and (tmp_path / "secret_key").read_text() == first
    assert config._secret_key() == first                      # same key after a restart
    monkeypatch.setenv("SECRET_KEY", "from-env")
    assert config._secret_key() == "from-env"


def test_clear_reports_starts_demo_from_zero(app):
    """`flask clear-reports` empties every report count but keeps the accounts."""
    import os
    from findit.models import (CommunityAlert, FoundItem, LostItem, Match, Notification,
                               CampusLocation, User)
    seed_demo(verbose=False)
    photos = [f.image_filename for f in FoundItem.query.all() if f.image_filename]
    assert LostItem.query.count() and FoundItem.query.count() and Match.query.count() and photos
    users_before = User.query.count()

    runner = app.test_cli_runner()
    refused = runner.invoke(args=["clear-reports"], input="n\n")
    assert refused.exit_code != 0 and LostItem.query.count()          # asks before deleting

    result = runner.invoke(args=["clear-reports", "--yes"])
    assert result.exit_code == 0, result.output
    for model in (LostItem, FoundItem, Match, CommunityAlert, Notification):
        assert model.query.count() == 0
    assert User.query.count() == users_before and CampusLocation.query.count()
    assert not any(os.path.exists(os.path.join(app.config["UPLOAD_FOLDER"], p)) for p in photos)

    # The demo starts again at number 1: the first new lost and found reports are #1, their match is #1.
    from tests.conftest import found_form, login, logout, lost_form
    from findit.demo_data import DEMO_PASSWORD
    client = app.test_client()
    login(client, "aarav@college.edu", DEMO_PASSWORD)
    client.post("/lost/new", data=lost_form())
    logout(client)
    login(client, "rahul@college.edu", DEMO_PASSWORD)
    client.post("/found/new", data=found_form())
    assert [i.id for i in LostItem.query.all()] == [1] and [i.id for i in FoundItem.query.all()] == [1]
    assert Match.query.first().id == 1

    runner.invoke(args=["clear-reports", "--yes", "--students"])
    assert User.query.filter_by(role="student").count() == 0
    assert User.query.filter_by(role="admin").count() >= 1
