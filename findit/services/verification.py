"""Proof of ownership and smart search.

* can_see_found()      who may see a found item's photo and details
* check_description()  checks a claimant's description against the hidden
                       details (see ai/visual_details.py), with attempt limits
* auto_check()         checks the owner's lost report once, for free
* claim_found_item()   claim from search: verify, create the match, tell the finder
* search_found_items() "airpods" -> earphones category -> open found items
* search_by_photo()    ranks open found items by how similar their photos look

Possible owners never see the photo, name, description, colour or brand of a
found item until they have described a hidden detail correctly, or the finder
has accepted their claim. Search results show only category, place and date.
"""
from datetime import datetime

from ..ai import image_processing, text_processing, visual_details
from ..extensions import db
from ..models import (CATEGORIES, CATEGORY_LABELS, ActivityLog, CommunityAlert, FoundItem, LostItem, Match,
                      MatchStatus, OwnershipCheck, Status)
from . import lifecycle
from .matching_service import prepare_report, score_pair
from .notifications import log_activity

MAX_ATTEMPTS = 3            # wrong descriptions per student and item
DAILY_FAILURE_LIMIT = 10    # wrong descriptions per student per day (all items)


# ---------------------------------------------------------------------------
# Who may see what
# ---------------------------------------------------------------------------
def can_see_found(found, user):
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if user.is_admin or found.user_id == user.id:
        return True
    if OwnershipCheck.query.filter_by(found_item_id=found.id, user_id=user.id, verified=True).count():
        return True
    # the finder accepted this student's claim
    return (found.matches.join(LostItem, Match.lost_item_id == LostItem.id)
            .filter(LostItem.user_id == user.id,
                    Match.status.in_((MatchStatus.ACCEPTED, MatchStatus.COMPLETED))).count() > 0)


def get_check(found, user, create=False):
    check = OwnershipCheck.query.filter_by(found_item_id=found.id, user_id=user.id).first()
    if check is None and create:
        check = OwnershipCheck(found_item_id=found.id, user_id=user.id, attempts=0, burned_groups="")
        db.session.add(check)
        db.session.flush()
    return check


def failures_today(user):
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return (ActivityLog.query.filter(ActivityLog.user_id == user.id, ActivityLog.action == "ownership_check_failed",
                                     ActivityLog.created_at >= midnight).count())


def attempts_left(check):
    return MAX_ATTEMPTS - (check.attempts if check else 0)


def is_locked(found, user):
    """No attempts left for this item."""
    return attempts_left(get_check(found, user)) <= 0


def daily_limit_reached(user):
    return failures_today(user) >= DAILY_FAILURE_LIMIT


def has_secret_details(found):
    """True if there is anything a claimant can be asked about."""
    return visual_details.check_claim("", found.category, found.visual_details, found.ocr_text or "",
                                      found.finder_note or "").status != "cannot_check"


def _public_text(found, user):
    """Community alerts of OTHER students for this kind of item: public, so
    whatever they say is no secret."""
    alerts = (CommunityAlert.query.join(LostItem)
              .filter(CommunityAlert.is_active.is_(True), CommunityAlert.category == found.category,
                      LostItem.user_id != user.id).all())
    return " ".join(a.message for a in alerts)


# ---------------------------------------------------------------------------
# Checking descriptions
# ---------------------------------------------------------------------------
def check_description(found, user, text, counts=True):
    """Check a description; updates the student's OwnershipCheck row.
    Returns (ClaimCheck, OwnershipCheck)."""
    check = get_check(found, user, create=True)
    if check.verified:
        return visual_details.ClaimCheck("verified", (check.matched or "").split(", ")), check
    burned = [g for g in (check.burned_groups or "").split(",") if g]
    result = visual_details.check_claim(text, found.category, found.visual_details, found.ocr_text or "",
                                        found.finder_note or "", burned_groups=burned,
                                        public_text=_public_text(found, user))
    if result.status == "verified":
        check.verified = True
        check.method = "description" if counts else "lost_report"
        check.matched = ", ".join(result.matched)[:255]
        log_activity("ownership_verified", f"Found #{found.id}: {check.matched}", user.id)
    elif result.status == "not_verified":
        check.burned_groups = ",".join(sorted(set(burned) | set(result.contradicted)))
        if counts:
            check.attempts += 1
            log_activity("ownership_check_failed", f"Found #{found.id} ({check.attempts}/{MAX_ATTEMPTS})", user.id)
    return result, check


def auto_check(match):
    """Check the owner's lost report once (does not use up an attempt), so an
    owner who already described the item well is verified straight away."""
    lost, found = match.lost_item, match.found_item
    check = get_check(found, lost.user, create=True)
    if check.auto_checked or check.verified:
        return check
    check.auto_checked = True
    text = " ".join(filter(None, (lost.item_name, lost.description, lost.brand, lost.identifying_marks,
                                  lost.user.name, lost.user.student_id)))
    check_description(found, lost.user, text, counts=False)
    return check


def submit_claim(match, user, text):
    """Owner's "this is mine" on a match. Returns the ClaimCheck status, or
    "locked". Verified claims and claims that cannot be checked go to the
    finder; wrong ones go to the finder only when no attempts are left."""
    found = match.found_item
    check = get_check(found, user, create=True)
    if check.verified:
        status = "verified"
    elif is_locked(found, user):
        status = "locked"
    else:
        status = check_description(found, user, text)[0].status
        if status == "not_verified" and attempts_left(check) > 0:
            return status          # let them try again
    match.claim_check = "verified" if status == "verified" else (
        "cannot_check" if status == "cannot_check" else "not_verified")
    lifecycle.request_claim(match, user, text)
    return status


# ---------------------------------------------------------------------------
# Claiming from search
# ---------------------------------------------------------------------------
def _lost_report_for(user, found, text):
    """The student's open lost report for this kind of item, or a new one."""
    lost = (user.lost_items.filter(LostItem.category == found.category, LostItem.status.in_(Status.OPEN))
            .order_by(LostItem.created_at.desc()).first())
    if lost is None:
        lost = LostItem(user_id=user.id, item_name=CATEGORY_LABELS.get(found.category, "Item"),
                        category=found.category, description=text, location_id=found.location_id,
                        lost_at=found.found_at)
        db.session.add(lost)
        db.session.flush()
        prepare_report(lost)
        log_activity("lost_reported", f"Lost #{lost.id} created from search claim", user.id)
    return lost


def claim_found_item(found, user, text):
    """Claim a found item seen in search results. Returns (status, match);
    match is None while the student can still try again."""
    check = get_check(found, user, create=True)
    if not check.verified and not is_locked(found, user):
        result, check = check_description(found, user, text)
        if result.status == "not_verified" and attempts_left(check) > 0:
            return "not_verified", None
    # verified, cannot be checked, or out of attempts: the finder gets the claim
    lost = _lost_report_for(user, found, text)
    match = Match.query.filter_by(lost_item_id=lost.id, found_item_id=found.id).first() or score_pair(lost, found)
    if match.status != MatchStatus.SUGGESTED:
        return "already_claimed", match
    return submit_claim(match, user, text), match


def existing_claim(found, user):
    """The student's match with this found item, if they already have one."""
    return (found.matches.join(LostItem, Match.lost_item_id == LostItem.id)
            .filter(LostItem.user_id == user.id).first())


# ---------------------------------------------------------------------------
# Smart search
# ---------------------------------------------------------------------------
# Extra words per category so "airpods" or "purse" find the right category.
CATEGORY_WORDS = {
    "id_card": "student identity card, college ID, badge, lanyard, library card",
    "earphones": "earbuds, airpods, headphones, headset, neckband, bluetooth earphones",
    "water_bottle": "water bottle, flask, sipper, tumbler, thermos",
    "books": "book, notebook, textbook, record, diary, lab manual",
    "calculator": "scientific calculator, casio fx-991",
    "wallet": "wallet, purse, card holder, money",
    "keys": "keys, car key, bike key, keychain, keyring, house key",
    "bag": "bag, backpack, laptop bag, handbag, sling bag, pouch",
    "watch": "watch, wristwatch, smartwatch, fitness band",
    "electronics": "charger, cable, power bank, pen drive, mouse, laptop charger, adapter",
    "phone": "mobile phone, smartphone, iphone, android phone",
    "spectacles": "spectacles, glasses, sunglasses, specs",
    "clothing": "jacket, hoodie, sweater, cap, scarf, clothes",
    "stationery": "pen, pencil, pencil box, geometry box, ruler",
    "umbrella": "umbrella",
}
SEARCH_MARGIN = 0.05        # categories this close to the best one are included
SEMANTIC_MIN = 0.30         # below this the query is too vague (cosine)


def search_categories(query):
    """Categories the query is about, best first (meaning-based with the
    sentence model; word overlap with the TF-IDF fallback)."""
    query = (query or "").strip()[:100]
    if not query:
        return []
    codes = [c for c, _ in CATEGORIES if c != "other"]
    texts = [f"{CATEGORY_LABELS[c]}: {CATEGORY_WORDS.get(c, '')}" for c in codes]
    sims, backend = text_processing.get_text_encoder().similarities(query, texts)
    best = max(sims)
    if best < (SEMANTIC_MIN if backend == "semantic" else 0.05):
        return []
    ranked = sorted(zip(codes, sims), key=lambda x: x[1], reverse=True)
    return [c for c, s in ranked if s >= best - SEARCH_MARGIN][:3]


def search_found_items(query, user):
    """Open found items in the matching categories that the user did not
    report themselves. Only public fields may be shown for these."""
    categories = search_categories(query)
    if not categories:
        return categories, []
    items = (FoundItem.query.filter(FoundItem.category.in_(categories), FoundItem.status.in_(Status.OPEN),
                                    FoundItem.user_id != user.id)
             .order_by(FoundItem.found_at.desc()).limit(50).all())
    return categories, items


# ---------------------------------------------------------------------------
# Search by photo
# ---------------------------------------------------------------------------
PHOTO_VERY_SIMILAR = 0.70      # rescaled photo similarity (same scale as the matching engine)
PHOTO_SIMILAR = 0.40


def photo_label(similarity):
    """Coarse label only: the exact score would make it easier to probe the hidden photo."""
    if similarity is None:
        return None
    if similarity >= PHOTO_VERY_SIMILAR:
        return "Looks very similar"
    if similarity >= PHOTO_SIMILAR:
        return "Looks similar"
    return None


def search_by_photo(img, query, user):
    """Rank open found items by how similar their photos look to ``img`` (a
    PIL image of the student's own item; it is never stored).

    Only words the student typed narrow the categories. CLIP's own category
    guess is NOT used as a filter: a wrong guess (a car key called an
    "electronic accessory") would hide the right item, while the photo
    similarity already puts items of the same kind first.
    Returns (categories, [(found_item, label or None)]) - most similar first,
    items without a comparable photo last."""
    encoder = image_processing.get_image_encoder()
    vec = encoder.embed(img)
    categories = search_categories(query)
    q = FoundItem.query.filter(FoundItem.status.in_(Status.OPEN), FoundItem.user_id != user.id)
    if categories:
        q = q.filter(FoundItem.category.in_(categories))
    scored = []
    for found in q.order_by(FoundItem.found_at.desc()).limit(300).all():
        similarity = None
        stored = found.get_image_embedding()
        if stored is not None and found.image_embedding_model == encoder.model_id:
            raw = image_processing.cosine(vec, stored)
            similarity = None if raw is None else image_processing.rescale(raw, encoder.backend)
        scored.append((found, similarity))
    scored.sort(key=lambda pair: -1 if pair[1] is None else pair[1], reverse=True)
    return categories, [(found, photo_label(sim)) for found, sim in scored[:50]]
