"""Application configuration.

Values come from environment variables (or a .env file) so that secrets are
never hard-coded. Sensible defaults let the project run straight away on a
student laptop.
"""
import os
import secrets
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
            url = prefix + (INSTANCE_DIR / path).as_posix()   # forward slashes also work on Windows
    return url


def _secret_key():
    """Use SECRET_KEY from the environment/.env. If it is not set, create a
    random key once and keep it in instance/secret_key, so every installation
    gets its own key and logins survive a restart."""
    key = os.environ.get("SECRET_KEY", "").strip()
    if key and key != "change-me-to-a-long-random-string":
        return key
    path = INSTANCE_DIR / "secret_key"
    try:
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        key = secrets.token_hex(32)
        path.write_text(key, encoding="utf-8")
        return key
    except OSError:
        return secrets.token_hex(32)   # read-only folder: random key for this run


class Config:
    SECRET_KEY = _secret_key()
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
    OCR_ENGINE = os.environ.get("FINDIT_OCR", "easyocr")   # "none" turns text reading off

    # Default matching configuration. Admins can override these from the
    # Settings page; the overrides are stored in the system_settings table.
    MATCH_WEIGHTS = {
        "text": 0.35,
        "image": 0.30,
        "colour": 0.10,
        "category": 0.10,
        "location": 0.10,
        "time": 0.05,
        "ocr": 0.35,    # extra component, only used when text is read from a photo
    }
    MATCH_HIGH_THRESHOLD = 80
    MATCH_POSSIBLE_THRESHOLD = 60
    MATCH_STORE_THRESHOLD = 40      # pairs scoring below this are not stored at all
    DUPLICATE_THRESHOLD = 88        # same-type reports above this are flagged as duplicates
    TIME_WINDOW_DAYS = 30           # found more than this many days after loss -> time score 0
    # ID cards: the text read from the card decides the score (see README, section 7)
    ID_CARD_SCORES = {"usn": 100, "name": 85, "address": 55, "conflict_cap": 30}

    WTF_CSRF_TIME_LIMIT = None      # tokens valid for the whole session


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    DISABLE_MODELS = True
    SECRET_KEY = "test-secret"
