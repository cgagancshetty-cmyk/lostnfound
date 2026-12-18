"""Start a demo from zero: remove every report and everything that hangs off it.

Kept: admin accounts, campus locations and the admin's settings (weights and
thresholds). Student accounts are kept too unless ``remove_students`` is True,
so the demo students can still log in.
"""
from flask import current_app

from ..extensions import db
from ..models import (ActivityLog, CommunityAlert, FoundItem, LostItem, Match, MatchMessage,
                      Notification, OwnershipCheck, Sighting, User)
from . import uploads


def clear_reports(remove_students=False):
    """Delete all reports, matches, alerts, notifications and uploaded photos.

    Returns a dict of how many rows of each kind were removed.
    """
    photos = set()
    for item in [*LostItem.query.all(), *FoundItem.query.all()]:
        photos.update(name for name in (item.image_filename, getattr(item, "blurred_filename", None)) if name)

    # Children before parents, so no foreign key points at a deleted row.
    removed = {}
    LostItem.query.update({LostItem.duplicate_of_id: None})
    FoundItem.query.update({FoundItem.duplicate_of_id: None, FoundItem.source_alert_id: None})
    for label, model in [("messages", MatchMessage), ("ownership checks", OwnershipCheck),
                         ("matches", Match), ("sightings", Sighting),
                         ("community alerts", CommunityAlert), ("found reports", FoundItem),
                         ("lost reports", LostItem), ("notifications", Notification),
                         ("activity log entries", ActivityLog)]:
        removed[label] = model.query.delete()
    if remove_students:
        removed["student accounts"] = User.query.filter(User.role != "admin").delete()
    db.session.commit()

    for name in photos:
        uploads.delete_image(name)
    removed["photos"] = len(photos)
    current_app.logger.info("Reports cleared: %s", removed)
    return removed
