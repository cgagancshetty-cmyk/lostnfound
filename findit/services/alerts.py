"""Community alerts: anonymous public notices for items that are still missing."""
import re

from ..extensions import db
from ..models import CommunityAlert

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE_RE = re.compile(r"(?:\+?\d[\s-]?){8,}")


def sanitise_public_text(text, max_len=220):
    """Remove e-mail addresses and phone numbers before text is shown publicly."""
    text = _EMAIL_RE.sub("[hidden]", text or "")
    text = _PHONE_RE.sub("[hidden]", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[:max_len].rsplit(" ", 1)[0] + "…"
    return text


def build_alert_text(lost):
    """e.g. 'Black wireless earphones reported missing near the Canteen.'
    Only public fields are used: never the owner's name, the brand-specific
    identifying marks or contact details."""
    name = lost.item_name.strip()
    if lost.colour and lost.colour.lower() not in name.lower():
        name = f"{lost.colour} {name}"
    name = name[0].upper() + name[1:]
    place = lost.location.name if lost.location else "on campus"
    title = f"{name} missing near {place}" if lost.location else f"{name} missing on campus"
    message = f"{name} reported missing near {place} on {lost.lost_at:%d %b %Y}."
    desc = sanitise_public_text(lost.description)
    if desc:
        message += f" Details: {desc}"
    message += " If you find something similar, please submit a found-item report."
    return title[:150], message


def create_or_update_alert(lost):
    alert = lost.alert
    title, message = build_alert_text(lost)
    if alert is None:
        alert = CommunityAlert(lost_item=lost, title=title, message=message,
                               category=lost.category, location_id=lost.location_id)
        db.session.add(alert)
    else:
        alert.title, alert.message = title, message
        alert.is_active = lost.is_open
    return alert


def deactivate_alert(lost):
    if lost.alert is not None:
        lost.alert.is_active = False
