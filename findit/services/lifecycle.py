"""Report life-cycle actions: recovery, closing, and the claim workflow.

Claim workflow (safe contact — no phone numbers or e-mails are shared):
    1. Owner opens a suggested match and sends a claim request with a private
       proof-of-ownership detail.                 match: suggested -> claim_requested
    2. Finder accepts (and suggests a handover place) or rejects.
                                                  match: -> accepted / rejected
    3. Owner and finder chat in the match thread to arrange the handover.
       On accept the owner gets a one-time 4-digit handover code.
    4. At the handover the finder (or the security desk / an admin) enters the
       owner's code -> match: completed, lost + found: recovered.
       (The owner can also confirm recovery themselves.)
"""
import hmac
import secrets

from ..extensions import db
from ..models import FoundItem, LostItem, Match, MatchStatus, Status, local_now
from .alerts import deactivate_alert
from .notifications import log_activity, notify


def _dismiss_other_matches(item, keep_match_id=None):
    for m in item.matches.filter(Match.status.in_(MatchStatus.ACTIVE)).all():
        if m.id != keep_match_id:
            m.status = MatchStatus.DISMISSED
            m.resolved_at = local_now()
            # release the other side if it no longer has active matches
            other = m.found_item if isinstance(item, LostItem) else m.lost_item
            refresh_status(other)


def refresh_status(item):
    """Recompute ACTIVE / POTENTIAL_MATCH / UNDER_VERIFICATION from matches."""
    if not item.is_open:
        return
    active = item.matches.filter(Match.status.in_(MatchStatus.ACTIVE)).all()
    if any(m.status in (MatchStatus.CLAIM_REQUESTED, MatchStatus.ACCEPTED) for m in active):
        item.status = Status.UNDER_VERIFICATION
    elif any(m.level in ("high", "possible") for m in active):
        item.status = Status.POTENTIAL_MATCH
    else:
        item.status = Status.ACTIVE


def mark_lost_recovered(lost: LostItem, match: Match = None):
    lost.status = Status.RECOVERED
    lost.closed_at = local_now()
    deactivate_alert(lost)
    if match is not None:
        match.status = MatchStatus.COMPLETED
        match.resolved_at = local_now()
        found = match.found_item
        found.status = Status.RECOVERED
        found.closed_at = local_now()
        _dismiss_other_matches(found, keep_match_id=match.id)
        notify(found.user_id, "Item returned to its owner",
               f"'{lost.item_name}' is now marked as back with its owner. Thank you for helping!",
               f"/matches/{match.id}", kind="recovered")
    _dismiss_other_matches(lost, keep_match_id=match.id if match else None)
    log_activity("item_recovered", f"Lost #{lost.id} recovered" + (f" via match #{match.id}" if match else ""),
                 lost.user_id)


def close_report(item, by_user, reason="closed"):
    item.status = Status.CLOSED
    item.closed_at = local_now()
    if isinstance(item, LostItem):
        deactivate_alert(item)
    _dismiss_other_matches(item)
    log_activity("report_closed", f"{item.kind.title()} #{item.id} closed ({reason})", by_user.id)


def request_claim(match: Match, owner, proof_message):
    match.status = MatchStatus.CLAIM_REQUESTED
    match.claim_message = proof_message
    match.lost_item.status = Status.UNDER_VERIFICATION
    match.found_item.status = Status.UNDER_VERIFICATION
    notify(match.found_item.user_id, "Someone has claimed the item you found",
           f"A student says the '{match.found_item.item_name}' you found is theirs. "
           "Review their proof of ownership and accept or reject the claim.",
           f"/matches/{match.id}", kind="claim")
    log_activity("claim_requested", f"Match #{match.id}", owner.id)


def respond_to_claim(match: Match, finder, accept: bool, note=""):
    if accept:
        match.status = MatchStatus.ACCEPTED
        new_handover_code(match)
        # the code itself is only shown on the owner's match page, never in a notification
        notify(match.lost_item.user_id, "Your claim was accepted",
               f"The finder accepted your claim for '{match.lost_item.item_name}'. "
               "Open the match page to see your handover code and arrange the handover.",
               f"/matches/{match.id}", kind="claim")
    else:
        match.status = MatchStatus.REJECTED
        match.resolved_at = local_now()
        notify(match.lost_item.user_id, "Your claim was not accepted",
               f"The finder did not accept your claim for '{match.lost_item.item_name}'. "
               "Your report stays active and we will keep looking for matches.",
               f"/matches/{match.id}", kind="claim")
        refresh_status(match.lost_item)
        refresh_status(match.found_item)
    log_activity("claim_" + ("accepted" if accept else "rejected"), f"Match #{match.id}", finder.id)


# ---------------------------------------------------------------------------
# Safe handover code
# ---------------------------------------------------------------------------
HANDOVER_MAX_ATTEMPTS = 5      # wrong codes before the owner must create a new one


def new_handover_code(match: Match):
    """A fresh random 4-digit code (0000-9999) for the owner to show at the handover."""
    match.handover_code = f"{secrets.randbelow(10000):04d}"
    match.handover_attempts = 0


def handover_locked(match: Match):
    return (match.handover_attempts or 0) >= HANDOVER_MAX_ATTEMPTS


def hand_over(match: Match, user, code: str):
    """The finder or an admin checks the owner's code before giving the item back.
    Returns "done", "wrong", "locked" or "not_accepted"."""
    if match.status != MatchStatus.ACCEPTED:
        return "not_accepted"
    if handover_locked(match):
        return "locked"
    code = (code or "").strip()
    if not match.handover_code or not hmac.compare_digest(code.encode(), match.handover_code.encode()):
        match.handover_attempts = (match.handover_attempts or 0) + 1
        log_activity("handover_code_wrong", f"Match #{match.id}", user.id)
        if handover_locked(match):
            notify(match.lost_item.user_id, "Handover code locked",
                   "The handover code was entered wrongly too many times. "
                   "Open the match page to create a new code.", f"/matches/{match.id}", kind="claim")
        return "locked" if handover_locked(match) else "wrong"
    match.handed_over_at = local_now()
    match.handed_over_by_id = user.id
    match.handover_code = None             # one-time: cannot be reused
    mark_lost_recovered(match.lost_item, match)
    notify(match.lost_item.user_id, "Item handed over",
           f"Your handover code was checked and '{match.lost_item.item_name}' was handed over to you.",
           f"/matches/{match.id}", kind="recovered")
    log_activity("item_handed_over", f"Match #{match.id} (code checked)", user.id)
    return "done"


HANDOVER_MESSAGES = {
    "done": ("Code correct: the item is marked as handed over to its owner.", "success"),
    "wrong": ("That code is not correct. Do not hand the item over yet.", "danger"),
    "locked": ("Too many wrong codes. The owner has to create a new code on their match page.", "danger"),
    "not_accepted": ("There is no accepted claim waiting for a handover on this match.", "warning"),
}


def handover_message(result, match):
    """(text, flash category) for the result of hand_over()."""
    text, category = HANDOVER_MESSAGES[result]
    if result == "wrong":
        left = HANDOVER_MAX_ATTEMPTS - match.handover_attempts
        text += f" {left} attempt{'s' if left != 1 else ''} left."
    return text, category


def dismiss_match(match: Match, user):
    match.status = MatchStatus.DISMISSED
    match.resolved_at = local_now()
    refresh_status(match.lost_item)
    refresh_status(match.found_item)
    log_activity("match_dismissed", f"Match #{match.id}", user.id)


def mark_found_returned(found: FoundItem, by_user):
    """Finder handed the item over outside the app (e.g. to security office)."""
    found.status = Status.RECOVERED
    found.closed_at = local_now()
    _dismiss_other_matches(found)
    log_activity("found_returned", f"Found #{found.id} returned", by_user.id)


def commit():
    db.session.commit()
