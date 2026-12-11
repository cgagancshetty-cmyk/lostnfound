"""Creating in-app notifications and activity-log entries."""
from ..extensions import db
from ..models import ActivityLog, Notification


def notify(user_id, title, message, link=None, kind="info"):
    note = Notification(user_id=user_id, title=title, message=message, link=link, kind=kind)
    db.session.add(note)
    return note


def log_activity(action, details="", user_id=None):
    entry = ActivityLog(action=action, details=(details or "")[:255], user_id=user_id)
    db.session.add(entry)
    return entry
