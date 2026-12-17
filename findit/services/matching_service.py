"""Connects the database with the AI matching engine.

* prepare_report()   builds the search text, caches AI embeddings and reads
                     the text on the photo (OCR)
* run_matching()     compares one report with all open reports of the other type,
                     stores Match rows (no duplicates) and sends notifications
* check_duplicates() flags near-identical reports of the same type for admin review
* rematch_all()      re-runs matching for every open report (admin button)
"""
import json
import logging
import os

from flask import current_app

from ..ai import image_processing, ocr, text_processing, visual_details
from ..ai.matching_engine import ItemFeatures, LocationInfo, MatchingEngine
from ..extensions import db
from ..models import CATEGORY_LABELS, FoundItem, LostItem, Match, MatchStatus, Status
from .notifications import log_activity, notify
from .settings import get_settings, match_config
from .uploads import image_path

log = logging.getLogger(__name__)

CANDIDATE_STATUSES = (Status.ACTIVE, Status.POTENTIAL_MATCH)


def get_engine(settings=None):
    return MatchingEngine(config=match_config(settings),
                          text_encoder=text_processing.get_text_encoder(),
                          image_encoder=image_processing.get_image_encoder())


def _text_model_id(encoder):
    return f"semantic:{encoder.model_name}" if encoder.is_semantic else None


# ---------------------------------------------------------------------------
# Feature preparation
# ---------------------------------------------------------------------------
def build_report_text(report):
    extra = getattr(report, "identifying_marks", None) or ""
    if report.kind == "found":
        details = [visual_details.describe(d) for d in report.visual_details]
        extra = " ".join(filter(None, [report.finder_note or ""] + details))
    return text_processing.build_search_text(
        item_name=report.item_name, category_label=CATEGORY_LABELS.get(report.category, ""),
        colour=report.colour or "", brand=report.brand or "",
        description=report.description or "", extra=extra,
    )


def prepare_report(report, ocr_boxes=None):
    """Compute search text and cache embeddings on the report row. For found
    items also store the private proof-of-ownership details."""
    _refresh_image_embedding(report, force=True)
    _refresh_ocr_text(report, ocr_boxes)
    if report.kind == "found":
        refresh_visual_details(report)    # before the text: details are part of it
    report.search_text = build_report_text(report)
    t_enc = text_processing.get_text_encoder()
    model_id = _text_model_id(t_enc)
    if model_id:
        report.set_text_embedding(t_enc.encode([report.search_text])[0], model_id)
    else:
        report.set_text_embedding(None, None)


def _refresh_ocr_text(report, boxes=None):
    """Read the text on the photo once (None = not read yet). On found items
    the text is also blurred in a copy of the photo shown to other students."""
    path = image_path(report.image_filename)
    reader = ocr.get_text_reader()
    needs_blur = report.kind == "found" and report.ocr_text and not image_path(report.blurred_filename)
    if report.ocr_text is not None and not needs_blur:
        return
    if path and boxes is None and reader.available:
        result = reader.read_detailed(path)
        if result is not None:
            report.ocr_text, boxes = result
    if path and report.kind == "found" and report.ocr_text and boxes:
        report.blurred_filename = save_blurred_copy(path, report.image_filename, boxes)


def save_blurred_copy(path, filename, boxes):
    try:
        blurred = ocr.blur_regions(image_processing.open_image(path), boxes)
        name = filename.rsplit(".", 1)[0] + "_blur.jpg"
        blurred.save(os.path.join(os.path.dirname(path), name), "JPEG", quality=85)
        return name
    except (OSError, ValueError) as exc:
        log.warning("Could not save blurred photo for %s: %s", filename, exc)
        return None


def refresh_visual_details(found):
    """Let CLIP look for hidden details (keychain character, logo, tag colour).
    Stored once; needs the CLIP photo embedding."""
    if found.visual_details_json is not None:
        return
    i_enc = image_processing.get_image_encoder()
    vec = found.get_image_embedding()
    if vec is None or not i_enc.is_pretrained or found.image_embedding_model != i_enc.model_id:
        return
    details = visual_details.detect(vec, found.category, i_enc.encode_texts)
    found.visual_details_json = json.dumps(details)


def _owner_details(report):
    """Owner's name, student ID and private details - only for comparing with
    text on a found item inside the engine, never displayed."""
    if report.kind != "lost" or report.user is None:
        return ""
    return " ".join(filter(None, (report.user.name, report.user.student_id, report.identifying_marks)))


def _refresh_image_embedding(report, force=False):
    i_enc = image_processing.get_image_encoder()
    path = image_path(report.image_filename)
    if not path:
        report.set_image_embedding(None, None)
        return
    if force or report.image_embedding is None or report.image_embedding_model != i_enc.model_id:
        try:
            report.set_image_embedding(i_enc.embed(path), i_enc.model_id)
        except Exception as exc:   # corrupted file etc. - matching continues without the photo
            log.warning("Image embedding failed for %s #%s: %s", report.kind, report.id, exc)
            report.set_image_embedding(None, None)


def to_features(report):
    """Convert a LostItem/FoundItem row into the engine's ItemFeatures."""
    t_enc = text_processing.get_text_encoder()
    if not report.search_text:
        report.search_text = build_report_text(report)
    model_id = _text_model_id(t_enc)
    if model_id and report.text_embedding_model != model_id:
        # cached vector missing or produced by another model -> recompute
        report.set_text_embedding(t_enc.encode([report.search_text])[0], model_id)
    _refresh_image_embedding(report)
    _refresh_ocr_text(report)
    if report.kind == "found":
        refresh_visual_details(report)     # reports saved before this feature existed

    loc = None
    if report.location is not None:
        loc = LocationInfo(name=report.location.name, zone=report.location.zone or "",
                           x=report.location.map_x or 0, y=report.location.map_y or 0)
    return ItemFeatures(
        report_id=report.id, kind=report.kind, text=report.search_text,
        category=report.category, colour=report.colour, location=loc,
        event_time=report.event_time,
        text_embedding=report.get_text_embedding() if model_id else None,
        image_embedding=report.get_image_embedding(),
        image_embedding_model=report.image_embedding_model,
        title=report.item_name,
        ocr_text=report.ocr_text or "",
        private_text=_owner_details(report),
    )


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------
def _candidates_for(report):
    other = FoundItem if report.kind == "lost" else LostItem
    return (other.query
            .filter(other.status.in_(CANDIDATE_STATUSES))
            .filter(other.user_id != report.user_id)     # never match a user's own reports
            .all())


def run_matching(report, settings=None, notify_users=True):
    """Match one report against all open reports of the opposite type.

    Returns the list of Match rows that were created or updated.
    """
    settings = settings or get_settings()
    if report.status not in CANDIDATE_STATUSES:
        return []
    candidates = _candidates_for(report)
    if not candidates:
        return []
    engine = get_engine(settings)
    query = to_features(report)
    by_id = {c.id: c for c in candidates}
    results = engine.match(query, [to_features(c) for c in candidates])

    saved = []
    for result in results:
        lost = report if report.kind == "lost" else by_id[result.lost_id]
        found = report if report.kind == "found" else by_id[result.found_id]
        match = _save_result(result, lost, found, settings, notify_users)
        if match is not None:
            saved.append(match)
    db.session.commit()
    return saved


def _save_result(result, lost, found, settings, notify_users, force=False):
    existing = Match.query.filter_by(lost_item_id=lost.id, found_item_id=found.id).first()
    if existing is None and result.score < float(settings["store_threshold"]) and not force:
        return None

    previous_level = existing.level if existing else None
    match = existing or Match(lost_item_id=lost.id, found_item_id=found.id)
    comps = result.components
    match.score = result.score
    match.level = result.level
    match.text_score, match.image_score = comps["text"], comps["image"]
    match.colour_score, match.category_score = comps["colour"], comps["category"]
    match.location_score, match.time_score = comps["location"], comps["time"]
    match.ocr_score = comps.get("ocr")
    match.reasons_json = json.dumps(result.reasons)
    match.engine_info = result.engine_info[:200]
    if existing is None:
        db.session.add(match)
    db.session.flush()   # assigns match.id for links

    if match.status in MatchStatus.ACTIVE and result.level in ("high", "possible"):
        for item in (lost, found):
            if item.status == Status.ACTIVE:
                item.status = Status.POTENTIAL_MATCH
        if notify_users and result.level != previous_level and previous_level != "high":
            _notify_match(match, lost, found, result.level)
    return match


def score_pair(lost, found):
    """Score one pair and store it even below the threshold (used when a
    student claims an item they found through search)."""
    settings = get_settings()
    result = get_engine(settings).match(to_features(lost), [to_features(found)])[0]
    return _save_result(result, lost, found, settings, notify_users=False, force=True)


def _notify_match(match, lost, found, level):
    link = f"/matches/{match.id}"
    score = int(round(match.score))
    positives = [r["text"] for r in match.reasons if r.get("positive")]
    why = " ".join(positives[:3])
    if level == "high":
        notify(lost.user_id, "Potential match found for your lost item",
               f"Your lost '{lost.item_name}' looks similar to a found item "
               f"(similarity score {score}%). {why}", link, kind="match")
        notify(found.user_id, "An owner may be looking for the item you found",
               f"The item you found ('{found.item_name}') looks similar to a lost-item report "
               f"(similarity score {score}%). {why}", link, kind="match")
    else:
        notify(lost.user_id, "Possible match to review",
               f"A found item may be your '{lost.item_name}' (similarity score {score}%). "
               f"Please check the photos and details.", link, kind="match")
    log_activity("match_found", f"Lost #{lost.id} <-> Found #{found.id}: {score}% ({level})")


def check_duplicates(report, settings=None):
    """Flag the report for admin review if it is nearly identical to another
    open report of the same type (e.g. the same item reported twice)."""
    settings = settings or get_settings()
    model = type(report)
    others = (model.query.filter(model.id != report.id)
              .filter(model.status.in_(Status.OPEN)).all())
    if not others:
        return None
    engine = get_engine(settings)
    scores = engine.duplicate_scores(to_features(report), [to_features(o) for o in others])
    if scores and scores[0][1] >= float(settings["duplicate_threshold"]):
        other_id, score = scores[0]
        report.needs_review = True
        report.duplicate_of_id = other_id
        report.review_reason = f"Possible duplicate of {report.kind} report #{other_id} (similarity {score:.0f}%)."
        log_activity("duplicate_flagged", f"{report.kind.title()} #{report.id}: {report.review_reason}")
        db.session.commit()
        return other_id
    return None


def rematch_all():
    """Re-run matching for every open lost report (covers all open pairs)."""
    settings = get_settings()
    total = 0
    for lost in LostItem.query.filter(LostItem.status.in_(CANDIDATE_STATUSES)).all():
        total += len(run_matching(lost, settings=settings))
    return total


def model_status():
    """Information shown on the admin dashboard."""
    t_enc = text_processing.get_text_encoder()
    i_enc = image_processing.get_image_encoder()
    reader = ocr.get_text_reader()
    return {
        "ocr_available": reader.available,
        "ocr_backend": reader.backend_label,
        "ocr_error": reader.load_error,
        "text_backend": t_enc.backend_label,
        "text_semantic": t_enc.is_semantic,
        "text_error": t_enc.load_error,
        "image_backend": i_enc.backend_label,
        "image_pretrained": i_enc.is_pretrained,
        "image_error": i_enc.load_error,
        "models_disabled": current_app.config.get("DISABLE_MODELS", False),
    }
