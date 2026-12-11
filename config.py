"""Application configuration.

Values come from environment variables (or a .env file) so that secrets are
never hard-coded. Sensible defaults let the project run straight away on a
student laptop.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
load_dotenv(BASE_DIR / ".env")


def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _database_url():
    url = os.environ.get("DATABASE_URL", "sqlite:///findit.db")
    # Put relative SQLite files inside instance/ so they are easy to find/delete.
    prefix = "sqlite:///"
    if url.startswith(prefix) and not url.startswith(prefix + "/") and ":memory:" not in url:
        path = url[len(prefix):]
        if not os.path.isabs(path):
            url = prefix + str(INSTANCE_DIR / path)
    return url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-only-insecure-key-change-me"
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Uploads
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or str(INSTANCE_DIR / "uploads")
    MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "5"))
    # Flask rejects any request body larger than this (413 error).
    MAX_CONTENT_LENGTH = (MAX_UPLOAD_MB + 1) * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
    IMAGE_MAX_SIDE = 1024  # uploaded photos are resized so the longest side is <= this

    ALLOWED_EMAIL_DOMAIN = os.environ.get("ALLOWED_EMAIL_DOMAIN", "").strip().lower()

    # AI models
    TEXT_MODEL_NAME = os.environ.get("FINDIT_TEXT_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    IMAGE_MODEL_NAME = os.environ.get("FINDIT_IMAGE_MODEL", "clip-ViT-B-32")
    DISABLE_MODELS = _env_bool("FINDIT_DISABLE_MODELS", False)

    # Default matching configuration. Admins can override these from the
    # Settings page; the overrides are stored in the system_settings table.
    MATCH_WEIGHTS = {
        "text": 0.35,
        "image": 0.30,
        "colour": 0.10,
        "category": 0.10,
        "location": 0.10,
        "time": 0.05,
    }
    MATCH_HIGH_THRESHOLD = 80
    MATCH_POSSIBLE_THRESHOLD = 60
    MATCH_STORE_THRESHOLD = 40      # pairs scoring below this are not stored at all
    DUPLICATE_THRESHOLD = 88        # same-type reports above this are flagged as duplicates
    LOCATION_MAX_DISTANCE_M = 600   # beyond this distance location similarity is 0
    TIME_WINDOW_DAYS = 30           # found more than this many days after loss -> time score 0

    WTF_CSRF_TIME_LIMIT = None      # tokens valid for the whole session


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    DISABLE_MODELS = True
    SECRET_KEY = "test-secret"
