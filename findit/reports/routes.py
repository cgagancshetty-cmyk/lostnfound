"""Reporting lost and found items, viewing and managing your own reports."""
import json
import os
import tempfile
from datetime import datetime

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..ai import attributes, image_processing, ocr
from ..decorators import student_required
from ..extensions import db
from ..forms import FoundItemForm, LostItemForm
from ..models import (CATEGORY_LABELS, CampusLocation, CommunityAlert, FoundItem, LostItem, Match,
                      MatchStatus, Status)
from ..services import lifecycle
from ..services.alerts import create_or_update_alert
from ..services.matching_service import check_duplicates, prepare_report, run_matching
from ..services.notifications import log_activity
from ..services.queries import location_choices
from ..services.settings import get_settings
from ..services.uploads import UploadError, allowed_extension, delete_image, image_path, save_image

bp = Blueprint("reports", __name__)


def _location_or_none(location_id):
    if not location_id:
        return None
    loc = db.session.get(CampusLocation, location_id)
    return loc.id if loc and loc.is_active else None


# ---------------------------------------------------------------------------
# Photo analysis ("zero-effort reporting")
# ---------------------------------------------------------------------------
def analyse_photo(path):
    """Run the image model on a photo and return suggestions.

    The model only *suggests*: the user can change every field before saving.
    """
    encoder = image_processing.get_image_encoder()
    result = {"category": None, "category_label": None, "confidence": None, "alternatives": [],
              "colour": None, "description": "", "model": encoder.backend_label,
              "category_available": encoder.is_pretrained}
    try:
        img = image_processing.open_image(path)
        result["colour"] = image_processing.detect_dominant_colour(img)
        vector = encoder.embed(img) if encoder.is_pretrained else None
        suggestions = encoder.suggest_categories(img, top_k=3, image_vector=vector)
    except Exception as exc:  # unreadable image etc.
        result["error"] = f"Could not analyse the photo ({type(exc).__name__})."
        return result
    if suggestions:
        cat, conf, prompt = suggestions[0]
        if conf >= image_processing.MIN_CATEGORY_CONFIDENCE:
            # Confident enough to pre-fill the form (the user can still change it).
            result.update(category=cat, category_label=CATEGORY_LABELS.get(cat), confidence=round(conf, 2),
                          matched_prompt=prompt)
            others = suggestions[1:]
        else:
            # Not sure: show the guesses but let the user choose.
            result["uncertain"] = True
            others = suggestions
        result["alternatives"] = [{"category": c, "label": CATEGORY_LABELS.get(c), "confidence": round(p, 2)}
                                  for c, p, _ in others]
    _add_text_reading(result, path)
    _add_attributes(result, img, vector, encoder)
    result["description"] = generate_description(result["category"], result["colour"],
                                                 result.get("matched_prompt"), attrs=result["attributes"])
    return result


def _ai_attributes(analysis, category):
    """The AI's attributes, unless the student chose a different category."""
    return analysis.get("attributes") if analysis.get("category") == category else None


def _add_attributes(result, img, vector, encoder):
    """Material, type, lid, strap... (CLIP) and shape (outline) of the item."""
    category = result["category"]
    found = attributes.detect(vector, category, encoder.encode_texts) if vector is not None else []
    colour = (attributes.clip_colour(vector, category, encoder.encode_texts, pixel_colour=result.get("colour"))
              if vector is not None else None)
    if colour:
        result["colour"] = colour       # CLIP is better than counting pixels when it is sure
    shape = attributes.outline_shape(img, category)
    if shape:
        found.append(shape)
    result["attributes"] = found
    result["item_name"] = result["category_label"]
    for attr in found:
        if attr["placement"] == "noun":       # "Backpack" is a better name than "Bag"
            result["item_name"] = attr["value"][0].upper() + attr["value"][1:]


def _add_text_reading(result, path):
    """Read the text on the photo. It is returned only to the person uploading
    the photo and used privately for matching (never in the description)."""
    reader = ocr.get_text_reader()
    result["ocr_available"] = reader.available
    detailed = reader.read_detailed(path) if reader.available else None
    result["ocr_text"], result["ocr_boxes"] = detailed if detailed else (None, None)
    if result["ocr_text"] and not result["category"] and ocr.looks_like_id_card(result["ocr_text"]):
        # CLIP was unsure, but the printed words look like an ID card.
        result.update(category="id_card", category_label=CATEGORY_LABELS["id_card"], confidence=None,
                      category_source="text", uncertain=False)
        result.pop("matched_prompt", None)
        result["alternatives"] = [a for a in result["alternatives"] if a["category"] != "id_card"]


def generate_description(category, colour, matched_prompt=None, location_name=None, attrs=None):
    """Template-based description from what the model detected, e.g.
    "Blue stainless steel water bottle, tall and slim, with a screw cap"."""
    if attrs is not None and category in attributes.ATTRIBUTES:
        text = attributes.describe(category, colour, attrs)
        if location_name:
            text += f", found near {location_name}"
        return text + "."
    if matched_prompt:
        thing = matched_prompt
        for article in ("a pair of ", "a bunch of ", "an ", "a "):
            if thing.startswith(article):
                thing = thing[len(article):]
                break
    elif category and category != "other":
        thing = CATEGORY_LABELS.get(category, "item").lower()
    else:
        thing = "item"
    text = f"{colour} {thing}" if colour and colour != "multicolour" else (
        f"multicoloured {thing}" if colour else thing)
    text = text[0].upper() + text[1:]
    if location_name:
        text += f", found near {location_name}"
    return text + "."


@bp.route("/api/analyze-image", methods=["POST"])
@student_required
def analyze_image():
    """AJAX endpoint used by the found-item form (CSRF token sent in a header)."""
    photo = request.files.get("photo")
    if not photo or not photo.filename:
        return jsonify({"error": "No photo uploaded."}), 400
    if not allowed_extension(photo.filename) or not image_processing.is_valid_image(photo):
        return jsonify({"error": "Please upload a JPG, PNG or WEBP image."}), 400
    fd, tmp = tempfile.mkstemp(suffix=".img")
    os.close(fd)
    try:
        photo.stream.seek(0)
        photo.save(tmp)
        return jsonify(analyse_photo(tmp))
    finally:
        os.remove(tmp)


# ---------------------------------------------------------------------------
# Report a lost item
# ---------------------------------------------------------------------------
@bp.route("/lost/new", methods=["GET", "POST"])
@student_required
def report_lost():
    form = LostItemForm()
    form.location_id.choices = location_choices()
    if request.method == "GET":
        form.lost_at.data = datetime.now().replace(second=0, microsecond=0)
    if form.validate_on_submit():
        if not form.location_id.data:
            form.location_id.errors.append("Please choose where you last saw it.")
            return render_template("reports/report_lost.html", form=form), 400
        try:
            filename = save_image(form.photo.data)
        except UploadError as exc:
            form.photo.errors.append(str(exc))
            return render_template("reports/report_lost.html", form=form), 400

        # Just a photo is enough: the AI fills in whatever the student left empty.
        analysis = analyse_photo(image_path(filename)) if filename else {}
        category = form.category.data or analysis.get("category")
        if not category:
            delete_image(filename)
            form.category.errors.append("The AI could not tell what this is. Please choose the category.")
            return render_template("reports/report_lost.html", form=form), 400
        colour = form.colour.data or analysis.get("colour")
        same_category = analysis.get("category") == category
        item_name = (form.item_name.data or "").strip() or (
            analysis.get("item_name") if same_category else None) or CATEGORY_LABELS.get(category, "Item")
        description = (form.description.data or "").strip() or generate_description(
            category, colour, analysis.get("matched_prompt") if same_category else None,
            attrs=_ai_attributes(analysis, category))

        lost = LostItem(
            user_id=current_user.id, item_name=item_name, category=category,
            description=description, colour=colour,
            brand=(form.brand.data or "").strip() or None, location_id=_location_or_none(form.location_id.data),
            location_detail=(form.location_detail.data or "").strip() or None, lost_at=form.lost_at.data,
            identifying_marks=(form.identifying_marks.data or "").strip() or None, image_filename=filename,
            ocr_text=analysis.get("ocr_text"),
        )
        db.session.add(lost)
        db.session.flush()
        prepare_report(lost)          # 1-2. save + searchable text + embeddings
        if form.post_alert.data:
            create_or_update_alert(lost)
        log_activity("lost_reported", f"Lost #{lost.id}: {lost.item_name}", current_user.id)
        db.session.commit()

        settings = get_settings()
        check_duplicates(lost, settings)
        matches = run_matching(lost, settings)     # 3. compare with found reports
        good = [m for m in matches if m.level in ("high", "possible")]
        if good:
            flash(f"Report saved. FindIT found {len(good)} possible match(es) — please review them below.", "warning")
        else:
            # 5. no match -> stays ACTIVE; new found reports are matched automatically
            flash("Report saved and kept ACTIVE. No matching found items yet — we will check every new "
                  "found report automatically and notify you.", "success")
        return redirect(url_for("reports.lost_detail", item_id=lost.id))
    return render_template("reports/report_lost.html", form=form)


# ---------------------------------------------------------------------------
# Report a found item
# ---------------------------------------------------------------------------
@bp.route("/found/new", methods=["GET", "POST"])
@student_required
def report_found():
    form = FoundItemForm()
    form.location_id.choices = location_choices()
    alert = None
    alert_id = request.args.get("alert", type=int) or form.alert_id.data
    if alert_id:
        alert = db.session.get(CommunityAlert, alert_id)
        if alert is None or not alert.is_active:
            alert = None
    if request.method == "GET":
        form.found_at.data = datetime.now().replace(second=0, microsecond=0)
        if alert:
            form.alert_id.data = alert.id
            form.category.data = alert.category
            if alert.location_id:
                form.location_id.data = alert.location_id

    if form.validate_on_submit():
        if not form.location_id.data:
            form.location_id.errors.append("Please choose where you found it.")
            return render_template("reports/report_found.html", form=form, alert=alert), 400
        try:
            filename = save_image(form.photo.data)
        except UploadError as exc:
            form.photo.errors.append(str(exc))
            return render_template("reports/report_found.html", form=form, alert=alert), 400

        analysis = analyse_photo(image_path(filename)) if filename else {}
        category = form.category.data or analysis.get("category") or "other"
        colour = form.colour.data or analysis.get("colour")
        location_id = _location_or_none(form.location_id.data)
        loc = db.session.get(CampusLocation, location_id) if location_id else None
        auto_description = generate_description(category, colour, analysis.get("matched_prompt"),
                                                loc.name if loc else None, attrs=_ai_attributes(analysis, category))
        found = FoundItem(
            user_id=current_user.id,
            item_name=(form.item_name.data or "").strip() or (
                CATEGORY_LABELS[category] if category in CATEGORY_LABELS and category != "other" else "Found item"),
            category=category, colour=colour, brand=(form.brand.data or "").strip() or None,
            description=(form.description.data or "").strip() or auto_description,
            location_id=location_id, location_detail=(form.location_detail.data or "").strip() or None,
            found_at=form.found_at.data, handover_point=(form.handover_point.data or "").strip() or None,
            image_filename=filename, ai_suggested_category=analysis.get("category"),
            ai_confidence=analysis.get("confidence"), ai_description=auto_description if filename else None,
            ocr_text=analysis.get("ocr_text"),
            finder_note=(form.finder_note.data or "").strip() or None,
            source_alert_id=alert.id if alert else None,
        )
        db.session.add(found)
        db.session.flush()
        prepare_report(found, ocr_boxes=analysis.get("ocr_boxes"))
        log_activity("found_reported", f"Found #{found.id}: {found.item_name}", current_user.id)
        db.session.commit()

        settings = get_settings()
        check_duplicates(found, settings)
        matches = run_matching(found, settings)   # checks ALL active lost reports
        good = [m for m in matches if m.level in ("high", "possible")]
        if good:
            flash(f"Thank you! Your report matches {len(good)} lost-item report(s). "
                  "The owner(s) have been notified.", "success")
        else:
            flash("Thank you! Your found report is saved. We will notify you if an owner reports it lost.",
                  "success")
        return redirect(url_for("reports.found_detail", item_id=found.id))
    return render_template("reports/report_found.html", form=form, alert=alert)


# ---------------------------------------------------------------------------
# My reports and report detail pages
# ---------------------------------------------------------------------------
@bp.route("/my-reports")
@student_required
def my_reports():
    status = request.args.get("status", "")
    lost_q = current_user.lost_items.order_by(LostItem.created_at.desc())
    found_q = current_user.found_items.order_by(FoundItem.created_at.desc())
    if status in Status.LABELS:
        lost_q = lost_q.filter(LostItem.status == status)
        found_q = found_q.filter(FoundItem.status == status)
    return render_template("reports/my_reports.html", lost_items=lost_q.all(), found_items=found_q.all(),
                           status=status, tab=request.args.get("tab", "lost"))


def _get_own(model, item_id):
    item = db.session.get(model, item_id)
    if item is None:
        abort(404)
    if item.user_id != current_user.id and not current_user.is_admin:
        abort(403)   # users can never open other users' private reports
    return item


def _visible_matches(item):
    q = item.matches.order_by(Match.score.desc())
    if not current_user.is_admin:
        q = q.filter(Match.level.in_(("high", "possible")))
    return q.all()


@bp.route("/lost/<int:item_id>")
@student_required
def lost_detail(item_id):
    item = _get_own(LostItem, item_id)
    sightings = item.alert.sightings.all() if item.alert else []
    return render_template("reports/detail.html", item=item, kind="lost", matches=_visible_matches(item),
                           sightings=sightings)


@bp.route("/found/<int:item_id>")
@student_required
def found_detail(item_id):
    item = _get_own(FoundItem, item_id)
    return render_template("reports/detail.html", item=item, kind="found", sightings=[], matches=_visible_matches(item))


@bp.route("/lost/<int:item_id>/recovered", methods=["POST"])
@student_required
def lost_recovered(item_id):
    item = _get_own(LostItem, item_id)
    if not item.is_open:
        flash("This report is already closed.", "info")
    else:
        lifecycle.mark_lost_recovered(item)
        db.session.commit()
        flash("Great news! The report is marked as recovered.", "success")
    return redirect(url_for("reports.lost_detail", item_id=item.id))


@bp.route("/found/<int:item_id>/returned", methods=["POST"])
@student_required
def found_returned(item_id):
    item = _get_own(FoundItem, item_id)
    if item.is_open:
        lifecycle.mark_found_returned(item, current_user)
        db.session.commit()
        flash("Marked as returned to the owner. Thank you for helping!", "success")
    return redirect(url_for("reports.found_detail", item_id=item.id))


@bp.route("/<kind>/<int:item_id>/close", methods=["POST"])
@student_required
def close_report(kind, item_id):
    model = {"lost": LostItem, "found": FoundItem}.get(kind) or abort(404)
    item = _get_own(model, item_id)
    if item.is_open:
        lifecycle.close_report(item, current_user, reason="withdrawn by reporter")
        db.session.commit()
        flash("Report withdrawn and closed.", "info")
    return redirect(url_for(f"reports.{kind}_detail", item_id=item.id))


@bp.route("/<kind>/<int:item_id>/rematch", methods=["POST"])
@student_required
def rematch(kind, item_id):
    model = {"lost": LostItem, "found": FoundItem}.get(kind) or abort(404)
    item = _get_own(model, item_id)
    matches = run_matching(item)
    good = [m for m in matches if m.level in ("high", "possible") and m.status in MatchStatus.ACTIVE]
    flash(f"Matching re-run: {len(good)} possible match(es)." if good else
          "Matching re-run: no matches above the threshold yet.", "info")
    return redirect(url_for(f"reports.{kind}_detail", item_id=item.id))


@bp.route("/<kind>/<int:item_id>/delete-photo", methods=["POST"])
@student_required
def delete_photo(kind, item_id):
    model = {"lost": LostItem, "found": FoundItem}.get(kind) or abort(404)
    item = _get_own(model, item_id)
    if item.image_filename:
        delete_image(item.image_filename)
        item.image_filename = None
        item.set_image_embedding(None, None)
        item.ocr_text = None    # the text read from the photo goes with it
        if kind == "found":     # ... and so do the hidden details seen on it
            delete_image(item.blurred_filename)
            item.blurred_filename = None
            item.visual_details_json = None
        db.session.commit()
        flash("Photo removed.", "info")
    return redirect(url_for(f"reports.{kind}_detail", item_id=item.id))


@bp.route("/found/<int:item_id>/details", methods=["POST"])
@student_required
def update_hidden_details(item_id):
    """The finder corrects the hidden details: remove a wrong AI detail or
    change the private note."""
    item = _get_own(FoundItem, item_id)
    remove = request.form.get("remove", "")
    if remove:
        item.visual_details_json = json.dumps([d for d in item.visual_details if d["label"] != remove])
        flash("Detail removed.", "info")
    else:
        note = (request.form.get("finder_note") or "").strip()[:500]
        item.finder_note = note or None
        flash("Private note saved.", "success")
    prepare_report(item)      # the details are part of the matching text
    db.session.commit()
    return redirect(url_for("reports.found_detail", item_id=item.id))
