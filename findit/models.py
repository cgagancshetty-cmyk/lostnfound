"""SQLAlchemy database models (tables).

Tables
------
users, campus_locations, lost_items, found_items, matches, match_messages,
ownership_checks, notifications, community_alerts, sightings, system_settings, activity_logs
"""
import json
from datetime import datetime

import numpy as np
from flask_login import UserMixin
from sqlalchemy.orm import declared_attr
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


def local_now():
    # All times are stored as naive *local* times (the laptop's clock), the same
    # as the times students type into the forms. SQLite has no time zones.
    return datetime.now()


# ---------------------------------------------------------------------------
# Constants used across the app
# ---------------------------------------------------------------------------
CATEGORIES = [
    ("id_card", "ID Card"),
    ("earphones", "Earphones & Headphones"),
    ("water_bottle", "Water Bottle"),
    ("books", "Books & Notebooks"),
    ("calculator", "Calculator"),
    ("wallet", "Wallet & Purse"),
    ("keys", "Keys"),
    ("bag", "Bag"),
    ("watch", "Watch"),
    ("electronics", "Electronic Accessory"),
    ("phone", "Mobile Phone"),
    ("spectacles", "Spectacles"),
    ("clothing", "Clothing"),
    ("stationery", "Stationery"),
    ("umbrella", "Umbrella"),
    ("other", "Other"),
]
CATEGORY_LABELS = dict(CATEGORIES)

COLOURS = [
    "black", "white", "grey", "silver", "blue", "navy", "red", "maroon", "pink",
    "purple", "green", "yellow", "orange", "brown", "beige", "gold", "multicolour",
]


class Status:
    """Report statuses (shared by lost and found reports)."""
    ACTIVE = "active"
    POTENTIAL_MATCH = "potential_match"
    UNDER_VERIFICATION = "under_verification"
    RECOVERED = "recovered"
    CLOSED = "closed"

    OPEN = (ACTIVE, POTENTIAL_MATCH, UNDER_VERIFICATION)
    LABELS = {
        ACTIVE: "Active",
        POTENTIAL_MATCH: "Potential Match",
        UNDER_VERIFICATION: "Under Verification",
        RECOVERED: "Recovered",
        CLOSED: "Closed",
    }


class MatchStatus:
    SUGGESTED = "suggested"          # found by the AI, nobody acted yet
    CLAIM_REQUESTED = "claim_requested"  # owner says "this is mine"
    ACCEPTED = "accepted"            # finder agreed to hand it over
    REJECTED = "rejected"            # finder rejected the claim
    DISMISSED = "dismissed"          # either party said "not a match"
    COMPLETED = "completed"          # owner confirmed recovery

    ACTIVE = (SUGGESTED, CLAIM_REQUESTED, ACCEPTED)
    LABELS = {
        SUGGESTED: "Suggested",
        CLAIM_REQUESTED: "Claim requested",
        ACCEPTED: "Handover agreed",
        REJECTED: "Claim rejected",
        DISMISSED: "Dismissed",
        COMPLETED: "Recovered",
    }


class TimestampMixin:
    created_at = db.Column(db.DateTime, default=local_now, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=local_now, onupdate=local_now, nullable=False)


# ---------------------------------------------------------------------------
# Users and locations
# ---------------------------------------------------------------------------
class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    student_id = db.Column(db.String(30))
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student")  # student | admin
    is_enabled = db.Column(db.Boolean, nullable=False, default=True)
    last_login_at = db.Column(db.DateTime)

    lost_items = db.relationship("LostItem", back_populates="user", lazy="dynamic")
    found_items = db.relationship("FoundItem", back_populates="user", lazy="dynamic",
                                  foreign_keys="FoundItem.user_id")
    notifications = db.relationship("Notification", back_populates="user", lazy="dynamic",
                                    cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_active(self):  # used by Flask-Login: disabled accounts cannot log in
        return self.is_enabled

    def unread_notification_count(self):
        return self.notifications.filter_by(is_read=False).count()

    def __repr__(self):
        return f"<User {self.email}>"


class CampusLocation(TimestampMixin, db.Model):
    """A place on campus. map_x / map_y are approximate positions in metres on
    a simple campus grid; they let the matching engine estimate distance."""
    __tablename__ = "campus_locations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    zone = db.Column(db.String(60), nullable=False, default="General")
    map_x = db.Column(db.Float, nullable=False, default=0)
    map_y = db.Column(db.Float, nullable=False, default=0)
    description = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    def __repr__(self):
        return f"<Location {self.name}>"


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
class ReportMixin(TimestampMixin):
    """Columns shared by LostItem and FoundItem."""
    id = db.Column(db.Integer, primary_key=True)
    item_name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(30), nullable=False, index=True)
    description = db.Column(db.Text, default="")
    colour = db.Column(db.String(30))
    brand = db.Column(db.String(60))
    location_detail = db.Column(db.String(150))   # e.g. "second row, near window"
    image_filename = db.Column(db.String(120))
    status = db.Column(db.String(30), nullable=False, default=Status.ACTIVE, index=True)

    # Searchable text + cached AI features (embeddings stored as raw float32 bytes)
    search_text = db.Column(db.Text, default="")
    text_embedding = db.Column(db.LargeBinary)
    text_embedding_model = db.Column(db.String(120))
    image_embedding = db.Column(db.LargeBinary)
    image_embedding_model = db.Column(db.String(120))
    # Text read from the photo (OCR). PRIVATE: shown only to the reporter and
    # admins. None = not read yet, "" = read but no text found.
    ocr_text = db.Column(db.Text)

    # Admin review
    needs_review = db.Column(db.Boolean, nullable=False, default=False, index=True)
    review_reason = db.Column(db.String(255))
    closed_at = db.Column(db.DateTime)

    @declared_attr
    def user_id(cls):
        return db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    @declared_attr
    def location_id(cls):
        return db.Column(db.Integer, db.ForeignKey("campus_locations.id"), index=True)

    @declared_attr
    def location(cls):
        return db.relationship("CampusLocation")

    # --- helpers ---
    @property
    def category_label(self):
        return CATEGORY_LABELS.get(self.category, self.category.title())

    @property
    def status_label(self):
        return Status.LABELS.get(self.status, self.status)

    @property
    def is_open(self):
        return self.status in Status.OPEN

    @property
    def location_name(self):
        return self.location.name if self.location else (self.location_detail or "Unknown location")

    def get_text_embedding(self):
        if self.text_embedding is None:
            return None
        return np.frombuffer(self.text_embedding, dtype=np.float32)

    def set_text_embedding(self, vector, model_name):
        self.text_embedding = None if vector is None else np.asarray(vector, dtype=np.float32).tobytes()
        self.text_embedding_model = None if vector is None else model_name

    def get_image_embedding(self):
        if self.image_embedding is None:
            return None
        return np.frombuffer(self.image_embedding, dtype=np.float32)

    def set_image_embedding(self, vector, model_name):
        self.image_embedding = None if vector is None else np.asarray(vector, dtype=np.float32).tobytes()
        self.image_embedding_model = None if vector is None else model_name


class LostItem(ReportMixin, db.Model):
    __tablename__ = "lost_items"
    kind = "lost"

    lost_at = db.Column(db.DateTime, nullable=False, index=True)
    # Private details known only to the owner (used for matching and to prove
    # ownership). Never shown in community alerts or to finders.
    identifying_marks = db.Column(db.Text)
    duplicate_of_id = db.Column(db.Integer, db.ForeignKey("lost_items.id"))

    user = db.relationship("User", back_populates="lost_items")
    matches = db.relationship("Match", back_populates="lost_item", lazy="dynamic",
                              cascade="all, delete-orphan")
    alert = db.relationship("CommunityAlert", back_populates="lost_item", uselist=False,
                            cascade="all, delete-orphan")

    @property
    def event_time(self):
        return self.lost_at

    def __repr__(self):
        return f"<LostItem {self.id} {self.item_name}>"


class FoundItem(ReportMixin, db.Model):
    __tablename__ = "found_items"
    kind = "found"

    found_at = db.Column(db.DateTime, nullable=False, index=True)
    handover_point = db.Column(db.String(150))   # where the item is kept now
    is_verified = db.Column(db.Boolean, nullable=False, default=False, index=True)
    verified_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    ai_suggested_category = db.Column(db.String(30))
    ai_confidence = db.Column(db.Float)
    ai_description = db.Column(db.Text)
    source_alert_id = db.Column(db.Integer, db.ForeignKey("community_alerts.id"))
    duplicate_of_id = db.Column(db.Integer, db.ForeignKey("found_items.id"))
    # PRIVATE proof-of-ownership data: never shown to possible owners.
    finder_note = db.Column(db.Text)            # "anything only the owner would know?"
    visual_details_json = db.Column(db.Text)    # details CLIP saw (None = not analysed yet)
    blurred_filename = db.Column(db.String(120))  # copy of the photo with text blurred

    user = db.relationship("User", back_populates="found_items", foreign_keys="FoundItem.user_id")
    matches = db.relationship("Match", back_populates="found_item", lazy="dynamic",
                              cascade="all, delete-orphan")

    @property
    def event_time(self):
        return self.found_at

    @property
    def visual_details(self):
        try:
            return json.loads(self.visual_details_json) if self.visual_details_json else []
        except ValueError:
            return []

    def __repr__(self):
        return f"<FoundItem {self.id} {self.item_name}>"


# ---------------------------------------------------------------------------
# Matches and the claim workflow
# ---------------------------------------------------------------------------
class Match(TimestampMixin, db.Model):
    __tablename__ = "matches"
    # One row per (lost, found) pair -> duplicate matches are impossible.
    __table_args__ = (db.UniqueConstraint("lost_item_id", "found_item_id", name="uq_match_pair"),)

    id = db.Column(db.Integer, primary_key=True)
    lost_item_id = db.Column(db.Integer, db.ForeignKey("lost_items.id"), nullable=False, index=True)
    found_item_id = db.Column(db.Integer, db.ForeignKey("found_items.id"), nullable=False, index=True)
    score = db.Column(db.Float, nullable=False, index=True)      # 0-100
    level = db.Column(db.String(20), nullable=False)             # high | possible | low

    # Individual component scores (0-1, NULL when the information was missing)
    text_score = db.Column(db.Float)
    image_score = db.Column(db.Float)
    colour_score = db.Column(db.Float)
    category_score = db.Column(db.Float)
    location_score = db.Column(db.Float)
    time_score = db.Column(db.Float)
    ocr_score = db.Column(db.Float)
    reasons_json = db.Column(db.Text, default="[]")
    engine_info = db.Column(db.String(200))    # which AI backends produced the score

    status = db.Column(db.String(30), nullable=False, default=MatchStatus.SUGGESTED, index=True)
    claim_message = db.Column(db.Text)       # owner's proof-of-ownership note
    # Result of the automatic check of the claim against the hidden details:
    # verified | not_verified | cannot_check (None = no claim yet)
    claim_check = db.Column(db.String(20))
    resolved_at = db.Column(db.DateTime)
    # Safe handover: a one-time code the owner shows when collecting the item
    handover_code = db.Column(db.String(4))
    handover_attempts = db.Column(db.Integer, nullable=False, default=0)    # wrong codes entered
    handed_over_at = db.Column(db.DateTime)
    handed_over_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))     # finder or admin who checked it

    lost_item = db.relationship("LostItem", back_populates="matches")
    found_item = db.relationship("FoundItem", back_populates="matches")
    messages = db.relationship("MatchMessage", back_populates="match", order_by="MatchMessage.created_at",
                               cascade="all, delete-orphan")
    handed_over_by = db.relationship("User", foreign_keys=[handed_over_by_id])

    @property
    def reasons(self):
        try:
            return json.loads(self.reasons_json or "[]")
        except ValueError:
            return []

    @property
    def status_label(self):
        return MatchStatus.LABELS.get(self.status, self.status)

    @property
    def is_active(self):
        return self.status in MatchStatus.ACTIVE

    def component_scores(self):
        return {
            "text": self.text_score, "image": self.image_score, "colour": self.colour_score,
            "category": self.category_score, "location": self.location_score, "time": self.time_score,
            "ocr": self.ocr_score,
        }

    def involves(self, user):
        return user.is_admin or user.id in (self.lost_item.user_id, self.found_item.user_id)


class MatchMessage(db.Model):
    """In-app messages between owner and finder: lets them arrange a handover
    without exposing phone numbers or e-mail addresses."""
    __tablename__ = "match_messages"

    id = db.Column(db.Integer, primary_key=True)
    match_id = db.Column(db.Integer, db.ForeignKey("matches.id"), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=local_now, nullable=False)

    match = db.relationship("Match", back_populates="messages")
    sender = db.relationship("User")


class OwnershipCheck(TimestampMixin, db.Model):
    """A student's attempts to prove a found item is theirs (one row per
    student and item). Until ``verified`` the photo stays hidden from them."""
    __tablename__ = "ownership_checks"
    __table_args__ = (db.UniqueConstraint("found_item_id", "user_id", name="uq_check_pair"),)

    id = db.Column(db.Integer, primary_key=True)
    found_item_id = db.Column(db.Integer, db.ForeignKey("found_items.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)       # failed attempts
    verified = db.Column(db.Boolean, nullable=False, default=False)
    method = db.Column(db.String(20))         # description | lost_report | finder
    auto_checked = db.Column(db.Boolean, nullable=False, default=False)   # lost report already tried
    burned_groups = db.Column(db.String(100), default="")   # kinds of detail answered wrongly
    matched = db.Column(db.String(255))       # what was described correctly (for the finder)

    found_item = db.relationship("FoundItem")
    user = db.relationship("User")


# ---------------------------------------------------------------------------
# Notifications, community alerts, sightings
# ---------------------------------------------------------------------------
class Notification(db.Model):
    __tablename__ = "notifications"
    __table_args__ = (db.Index("ix_notification_user_read", "user_id", "is_read"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    kind = db.Column(db.String(30), nullable=False, default="info")  # match | claim | sighting | info | recovered
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=local_now, nullable=False, index=True)

    user = db.relationship("User", back_populates="notifications")


class CommunityAlert(TimestampMixin, db.Model):
    """Anonymous public alert for a lost item that has not been found yet."""
    __tablename__ = "community_alerts"

    id = db.Column(db.Integer, primary_key=True)
    lost_item_id = db.Column(db.Integer, db.ForeignKey("lost_items.id"), nullable=False, unique=True)
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(30), nullable=False, index=True)
    location_id = db.Column(db.Integer, db.ForeignKey("campus_locations.id"))
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)

    lost_item = db.relationship("LostItem", back_populates="alert")
    location = db.relationship("CampusLocation")
    sightings = db.relationship("Sighting", back_populates="alert", lazy="dynamic",
                                cascade="all, delete-orphan")

    @property
    def category_label(self):
        return CATEGORY_LABELS.get(self.category, self.category.title())


class Sighting(db.Model):
    """'I think I saw something like this' — without claiming the item."""
    __tablename__ = "sightings"

    id = db.Column(db.Integer, primary_key=True)
    alert_id = db.Column(db.Integer, db.ForeignKey("community_alerts.id"), nullable=False, index=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    location_id = db.Column(db.Integer, db.ForeignKey("campus_locations.id"))
    seen_at = db.Column(db.DateTime, nullable=False)
    note = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=local_now, nullable=False)

    alert = db.relationship("CommunityAlert", back_populates="sightings")
    reporter = db.relationship("User")
    location = db.relationship("CampusLocation")


# ---------------------------------------------------------------------------
# Admin settings and activity log
# ---------------------------------------------------------------------------
class SystemSetting(db.Model):
    __tablename__ = "system_settings"

    key = db.Column(db.String(60), primary_key=True)
    value_json = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime, default=local_now, onupdate=local_now, nullable=False)


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(60), nullable=False)
    details = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=local_now, nullable=False, index=True)

    user = db.relationship("User")
