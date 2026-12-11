"""Shared pytest fixtures.

Tests run with an in-memory SQLite database, a temporary upload folder and
FINDIT_DISABLE_MODELS (fallback AI backends), so they are fast and work
offline. The pretrained-model code path is exercised with small fake
encoders (see FakeSemanticEncoder) and, when the real model is available,
by tests/test_real_models.py.
"""
import io
import os
import sys
from datetime import datetime, timedelta

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("FINDIT_DISABLE_MODELS", "1")

from config import TestConfig  # noqa: E402
from findit import create_app  # noqa: E402
from findit.demo_data import draw_item  # noqa: E402
from findit.extensions import db as _db  # noqa: E402
from findit.models import CampusLocation, User  # noqa: E402


@pytest.fixture
def app(tmp_path):
    class Cfg(TestConfig):
        UPLOAD_FOLDER = str(tmp_path / "uploads")
    app = create_app(Cfg)
    with app.app_context():
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db(app):
    return _db


def make_user(email="student@college.edu", name="Test Student", password="Password1", role="student"):
    user = User(name=name, email=email, role=role)
    user.set_password(password)
    _db.session.add(user)
    _db.session.commit()
    return user


def login(client, email, password="Password1", admin=False):
    url = "/admin/login" if admin else "/login"
    return client.post(url, data={"email": email, "password": password}, follow_redirects=True)


def logout(client):
    return client.post("/logout", follow_redirects=True)


def loc(name):
    return CampusLocation.query.filter_by(name=name).first()


def photo_file(kind="earbuds", variant=0, seed=1, fmt="JPEG", name="photo.jpg"):
    buf = io.BytesIO()
    draw_item(kind, variant, seed).save(buf, fmt)
    buf.seek(0)
    return (buf, name)


def lost_form(**overrides):
    data = {
        "item_name": "Wireless earbuds", "category": "earphones",
        "description": "Black wireless earbuds inside a small charging case",
        "colour": "black", "brand": "JBL", "location_id": str(loc("Canteen").id),
        "location_detail": "", "lost_at": (datetime.now() - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M"),
        "identifying_marks": "Initials AS inside the lid", "post_alert": "y",
    }
    data.update(overrides)
    return data


def found_form(**overrides):
    data = {
        "location_id": str(loc("Juice Corner").id),
        "found_at": (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
        "category": "earphones", "item_name": "Bluetooth earphones", "colour": "black",
        "description": "Black Bluetooth earphones with a storage box", "brand": "", "handover_point": "Security office",
        "location_detail": "",
    }
    data.update(overrides)
    return data


class FakeSemanticEncoder:
    """Stands in for the Sentence-Transformer in tests: maps each text to a
    bag-of-concepts vector, so related words land close together. It lets us
    test the *semantic* code path (cached embeddings, model ids) offline."""
    CONCEPTS = [
        {"earbuds", "earphones", "headphones", "bluetooth", "wireless", "airpods"},
        {"case", "box", "pouch", "charging", "storage"},
        {"bottle", "flask", "sipper", "steel", "water"},
        {"calculator", "casio", "scientific"},
        {"black", "dark"}, {"blue"}, {"wallet", "purse", "leather"},
    ]
    model_name = "fake-semantic"
    is_semantic = True
    backend = "semantic"
    backend_label = "Fake semantic encoder"
    load_error = None

    def _vec(self, text):
        words = set(text.lower().replace(".", " ").replace(",", " ").split())
        v = np.array([len(words & c) for c in self.CONCEPTS] + [0.3], dtype=np.float32)
        return v / np.linalg.norm(v)

    def encode(self, texts):
        return np.vstack([self._vec(t) for t in texts])

    def similarities(self, query_text, candidate_texts, query_vec=None, candidate_vecs=None):
        q = query_vec if query_vec is not None else self._vec(query_text)
        vecs = candidate_vecs or [None] * len(candidate_texts)
        out = [float(np.dot(q, v if v is not None else self._vec(t))) for t, v in zip(candidate_texts, vecs)]
        return out, "semantic"
