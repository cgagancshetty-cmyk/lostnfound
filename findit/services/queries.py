"""Small shared database queries used by several blueprints."""
from sqlalchemy import or_

from ..models import CampusLocation, FoundItem, LostItem, Match, MatchStatus


def location_choices(placeholder=True, placeholder_label="— Select location —"):
    """(id, label) pairs for location drop-downs (active locations only).
    The placeholder has id 0 (no location)."""
    locs = CampusLocation.query.filter_by(is_active=True).order_by(CampusLocation.zone, CampusLocation.name).all()
    choices = [(loc.id, f"{loc.name} ({loc.zone})") for loc in locs]
    return ([(0, placeholder_label)] if placeholder else []) + choices


def user_matches_query(user, statuses=MatchStatus.ACTIVE, min_level=("high", "possible")):
    """Matches involving the user's lost OR found reports."""
    q = (Match.query.join(LostItem, Match.lost_item_id == LostItem.id)
         .join(FoundItem, Match.found_item_id == FoundItem.id)
         .filter(or_(LostItem.user_id == user.id, FoundItem.user_id == user.id)))
    if statuses:
        q = q.filter(Match.status.in_(statuses))
    if min_level:
        # low-similarity pairs only appear once a student claimed the item from search
        q = q.filter(or_(Match.level.in_(min_level), Match.status != MatchStatus.SUGGESTED))
    return q
