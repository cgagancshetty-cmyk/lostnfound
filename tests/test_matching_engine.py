"""Unit tests for the AI matching engine (no Flask, no database).

Covers MATCH-1 … MATCH-8, MATCH-12 and spec test cases 4-7.
"""
import ast
import pathlib
from datetime import datetime, timedelta

import numpy as np
import pytest

from findit.ai import image_processing, text_processing
from findit.ai.matching_engine import (ItemFeatures, LocationInfo, MatchConfig, MatchingEngine,
                                       category_similarity, colour_similarity, location_similarity,
                                       time_similarity)
from findit.demo_data import draw_item
from tests.conftest import FakeSemanticEncoder

NOW = datetime(2026, 12, 1, 12, 0)
CANTEEN = LocationInfo("Canteen", "Student Life", 180, 280)
JUICE = LocationInfo("Juice Corner", "Student Life", 220, 300)
HOSTEL = LocationInfo("Boys Hostel", "Hostel", 650, 420)


@pytest.fixture
def fallback_engine():
    return MatchingEngine(MatchConfig(),
                          text_encoder=text_processing.TextEncoder(enabled=False),
                          image_encoder=image_processing.ImageEncoder(enabled=False))


def lost(text="Black wireless earbuds inside a small charging case. Category: Earphones & Headphones",
         **kw):
    base = dict(report_id=1, kind="lost", text=text, category="earphones", colour="black",
                location=CANTEEN, event_time=NOW)
    base.update(kw)
    return ItemFeatures(**base)


def found(text="Black Bluetooth earphones with a storage box. Category: Earphones & Headphones", **kw):
    base = dict(report_id=2, kind="found", text=text, category="earphones", colour="black",
                location=JUICE, event_time=NOW + timedelta(hours=20))
    base.update(kw)
    return ItemFeatures(**base)


# --- MATCH-1: engine is independent of Flask/DB ---------------------------
def test_engine_module_has_no_flask_or_db_imports():
    src = pathlib.Path(__file__).parents[1] / "findit" / "ai"
    for path in src.glob("*.py"):
        tree = ast.parse(path.read_text())
        names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        names += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        assert not any(n.startswith(("flask", "sqlalchemy")) or "models" in n for n in names), path


# --- Test 4: text similarity ------------------------------------------------
def test_text_similarity_ranks_paraphrase_above_unrelated(fallback_engine):
    query = lost()
    candidates = [
        found(report_id=10),
        found(report_id=11, text="Blue steel water bottle with dents. Category: Water Bottle", category="water_bottle"),
        found(report_id=12, text="Casio fx-991 scientific calculator. Category: Calculator", category="calculator"),
    ]
    results = fallback_engine.match(query, candidates)
    assert [r.found_id for r in results][0] == 10
    best = results[0]
    assert best.components["text"] > 0.5
    assert all(r.components["text"] < 0.2 for r in results[1:])


def test_semantic_backend_uses_cached_embeddings():
    enc = FakeSemanticEncoder()
    engine = MatchingEngine(MatchConfig(), text_encoder=enc, image_encoder=image_processing.ImageEncoder(enabled=False))
    q = lost(text_embedding=enc.encode(["black wireless earbuds charging case"])[0])
    c = found(text_embedding=enc.encode(["black bluetooth earphones storage box"])[0])
    r = engine.score_pair(q, c)
    assert r.components["text"] > 0.8
    assert "Fake semantic encoder" in r.engine_info


def test_tfidf_synonym_normalisation():
    assert text_processing.normalise_for_tfidf("Bluetooth Earbuds in a box") == "wireless earphone case"


def test_build_search_text_combines_fields():
    text = text_processing.build_search_text("earbuds", "Earphones", "black", "JBL", "In a case.", "sticker")
    assert text == "black earbuds. Category: Earphones. Brand: JBL. In a case. sticker"


# --- Test 5: image similarity ----------------------------------------------
def test_image_similarity_same_object_higher_than_different_object():
    enc = image_processing.ImageEncoder(enabled=False)
    bottle_a = enc.embed(draw_item("bottle", 0, 1))
    bottle_b = enc.embed(draw_item("bottle", 2, 7))
    id_card = enc.embed(draw_item("id_card", 2, 7))
    assert image_processing.cosine(bottle_a, bottle_b) > image_processing.cosine(bottle_a, id_card)


def test_image_component_used_when_both_photos_present(fallback_engine):
    enc = fallback_engine.image_encoder
    a = enc.embed(draw_item("earbuds", 0, 1))
    b = enc.embed(draw_item("earbuds", 1, 2))
    r = fallback_engine.score_pair(lost(image_embedding=a, image_embedding_model=enc.model_id),
                                   found(image_embedding=b, image_embedding_model=enc.model_id))
    assert r.components["image"] is not None and r.components["image"] > 0.5
    assert "image" in r.used_weights


def test_embeddings_from_different_models_are_not_compared(fallback_engine):
    v = np.ones(8, dtype=np.float32)
    r = fallback_engine.score_pair(lost(image_embedding=v, image_embedding_model="clip:x"),
                                   found(image_embedding=v, image_embedding_model="handcrafted:v1"))
    assert r.components["image"] is None


def test_dominant_colour_detection():
    assert image_processing.detect_dominant_colour(draw_item("bottle", 0, 1)) == "blue"
    assert image_processing.detect_dominant_colour(draw_item("earbuds", 0, 1)) == "black"


def test_category_suggestions_empty_without_pretrained_model():
    assert image_processing.ImageEncoder(enabled=False).suggest_categories(draw_item("bottle")) == []


# --- Test 6: missing images -> weights redistributed (MATCH-6) --------------
def test_missing_image_redistributes_weights(fallback_engine):
    r = fallback_engine.score_pair(lost(), found())
    assert r.components["image"] is None
    assert "image" not in r.used_weights
    assert abs(sum(r.used_weights.values()) - 1.0) < 1e-9
    # text keeps its relative importance: 0.35 / (1 - 0.30)
    assert abs(r.used_weights["text"] - 0.35 / 0.70) < 1e-9
    assert any("Photo comparison skipped" in reason["text"] for reason in r.reasons)


def test_all_information_missing_gives_zero(fallback_engine):
    r = fallback_engine.score_pair(lost(text="", category=None, colour=None, location=None, event_time=None),
                                   found(text="", category=None, colour=None, location=None, event_time=None))
    assert r.score == 0.0 and r.level == "low"


# --- Test 7: differing descriptions --------------------------------------
def test_different_items_score_low(fallback_engine):
    r = fallback_engine.score_pair(
        lost(),
        found(text="Brown leather wallet with cards. Category: Wallet & Purse", category="wallet",
              colour="brown", location=HOSTEL, event_time=NOW + timedelta(days=25)))
    assert r.level == "low" and r.score < 40


def test_paraphrase_with_matching_context_is_high(fallback_engine):
    r = fallback_engine.score_pair(lost(), found())
    assert r.level == "high", r
    positives = " ".join(x["text"] for x in r.reasons if x["positive"])
    assert "Same category" in positives and "Same colour" in positives and "Nearby" in positives


# --- component functions (MATCH-4) ----------------------------------------
def test_colour_similarity():
    assert colour_similarity("Black", "black") == 1.0
    assert colour_similarity("navy", "blue") == 0.7
    assert colour_similarity("gray", "silver") == 0.7
    assert colour_similarity("red", "green") == 0.0
    assert colour_similarity("multicolour", "red") == 0.3
    assert colour_similarity(None, "red") is None


def test_category_similarity():
    assert category_similarity("earphones", "earphones") == 1.0
    assert category_similarity("earphones", "electronics") == 0.5
    assert category_similarity("earphones", "wallet") == 0.0
    assert category_similarity("other", "wallet") is None


def test_location_similarity():
    assert location_similarity(CANTEEN, CANTEEN, 600) == 1.0
    near = location_similarity(CANTEEN, JUICE, 600)
    far = location_similarity(CANTEEN, HOSTEL, 600)
    assert near > 0.9 and far < near
    same_zone_far = location_similarity(LocationInfo("A", "Z", 0, 0), LocationInfo("B", "Z", 5000, 0), 600)
    assert same_zone_far == 0.5
    assert location_similarity(None, CANTEEN, 600) is None


def test_time_similarity():
    assert time_similarity(NOW, NOW + timedelta(days=1), 30, 24) == 1.0
    assert 0 < time_similarity(NOW, NOW + timedelta(days=10), 30, 24) < 1
    assert time_similarity(NOW, NOW + timedelta(days=40), 30, 24) == 0.0
    assert time_similarity(NOW, NOW - timedelta(days=3), 30, 24) == 0.0     # found before lost
    assert time_similarity(NOW, NOW - timedelta(hours=5), 30, 24) == 1.0    # small clock errors tolerated


def test_found_before_lost_reason(fallback_engine):
    r = fallback_engine.score_pair(lost(), found(event_time=NOW - timedelta(days=5)))
    assert any("before it was lost" in x["text"] for x in r.reasons)


# --- MATCH-5 / MATCH-7: configurable weights & thresholds -----------------
def test_weights_and_thresholds_are_configurable():
    cfg = MatchConfig(weights={"text": 0, "image": 0, "colour": 0, "category": 1, "location": 0, "time": 0},
                      high_threshold=95, possible_threshold=90)
    engine = MatchingEngine(cfg, text_encoder=text_processing.TextEncoder(enabled=False),
                            image_encoder=image_processing.ImageEncoder(enabled=False))
    r = engine.score_pair(lost(), found(text="totally different words"))
    assert r.score == 100.0 and r.level == "high"
    assert engine.level_for(92) == "possible" and engine.level_for(50) == "low"


def test_duplicate_scores_same_type(fallback_engine):
    a = lost(report_id=1)
    b = lost(report_id=2, event_time=NOW + timedelta(hours=3))
    c = lost(report_id=3, text="Blue bottle", category="water_bottle", colour="blue")
    scores = fallback_engine.duplicate_scores(a, [b, c])
    assert scores[0][0] == 2 and scores[0][1] > 90 and scores[1][1] < 60


# --- MATCH-11: graceful fallback when a model cannot load ------------------
def test_text_encoder_falls_back_when_model_cannot_load():
    enc = text_processing.TextEncoder(model_name="this/model-does-not-exist", enabled=True)
    assert enc.backend == "tfidf"            # no exception raised
    assert enc.load_error
    sims, backend = enc.similarities("black earbuds", ["black earphones", "blue bottle"])
    assert backend == "tfidf" and sims[0] > sims[1]


def test_image_encoder_falls_back_when_model_cannot_load():
    enc = image_processing.ImageEncoder(model_name="this/model-does-not-exist", enabled=True)
    assert enc.backend == "handcrafted" and enc.load_error
    assert enc.embed(draw_item("wallet")).shape == (72 + 144,)
