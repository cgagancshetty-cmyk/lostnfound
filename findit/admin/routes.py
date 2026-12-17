"""Administrator panel: statistics, report moderation, matches, users,
campus locations and matching settings."""
from collections import Counter, OrderedDict
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..ai.matching_engine import COMPONENTS
from ..decorators import admin_required
from ..extensions import db
from ..forms import HandoverForm, LocationForm, SettingsForm
from ..models import (CATEGORY_LABELS, ActivityLog, CampusLocation, FoundItem, LostItem, Match, MatchStatus,
                      Status, User)
from ..services import lifecycle
from ..services.matching_service import model_status, rematch_all, run_matching
from ..services.notifications import log_activity, notify
from ..services.settings import get_settings, save_settings

bp = Blueprint("admin", __name__, url_prefix="/admin")

MODELS = {"lost": LostItem, "found": FoundItem}


def _month_keys(n=6):
    today = datetime.now()
    keys = []
    y, m = today.year, today.month
    for _ in range(n):
        keys.append(f"{y}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(keys))


@bp.route("/")
@admin_required
def dashboard():
    lost_total = LostItem.query.count()
    recovered = LostItem.query.filter_by(status=Status.RECOVERED).count()
    stats = {
        "students": User.query.filter_by(role="student").count(),
        "lost": lost_total,
        "found": FoundItem.query.count(),
        "matches": Match.query.filter(Match.level.in_(("high", "possible")),
                                      Match.status.in_(MatchStatus.ACTIVE)).count(),
        "recovered": recovered,
        "unverified": FoundItem.query.filter(FoundItem.is_verified.is_(False),
                                             FoundItem.status.in_(Status.OPEN)).count(),
        "needs_review": LostItem.query.filter_by(needs_review=True).count()
                        + FoundItem.query.filter_by(needs_review=True).count(),
        "recovery_rate": round(100 * recovered / lost_total, 1) if lost_total else 0,
    }

    # Chart data (computed in Python to keep the SQL simple)
    months = _month_keys(6)
    monthly = OrderedDict((k, {"lost": 0, "found": 0}) for k in months)
    for (dt,) in db.session.query(LostItem.created_at).all():
        key = dt.strftime("%Y-%m")
        if key in monthly:
            monthly[key]["lost"] += 1
    for (dt,) in db.session.query(FoundItem.created_at).all():
        key = dt.strftime("%Y-%m")
        if key in monthly:
            monthly[key]["found"] += 1
    cat_counts = Counter(c for (c,) in db.session.query(LostItem.category).all()).most_common(8)
    status_counts = Counter(s for (s,) in db.session.query(LostItem.status).all())
    charts = {
        "months": [datetime.strptime(k, "%Y-%m").strftime("%b %Y") for k in months],
        "monthly_lost": [v["lost"] for v in monthly.values()],
        "monthly_found": [v["found"] for v in monthly.values()],
        "categories": [CATEGORY_LABELS.get(c, c) for c, _ in cat_counts],
        "category_counts": [n for _, n in cat_counts],
        "status_labels": [Status.LABELS[s] for s in Status.LABELS],
        "status_counts": [status_counts.get(s, 0) for s in Status.LABELS],
    }
    return render_template("admin/dashboard.html", stats=stats, charts=charts, ai=model_status(),
                           activity=ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(12).all())


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
@bp.route("/reports")
@admin_required
def reports():
    kind = request.args.get("kind", "lost")
    model = MODELS.get(kind) or abort(404)
    q = model.query
    status = request.args.get("status", "")
    if status in Status.LABELS:
        q = q.filter(model.status == status)
    if request.args.get("review"):
        q = q.filter(model.needs_review.is_(True))
    if kind == "found" and request.args.get("unverified"):
        q = q.filter(FoundItem.is_verified.is_(False))
    search = request.args.get("q", "").strip()
    if search:
        q = q.filter(model.item_name.ilike(f"%{search}%") | model.description.ilike(f"%{search}%"))
    page = request.args.get("page", 1, type=int)
    pagination = q.order_by(model.created_at.desc()).paginate(page=page, per_page=15, error_out=False)
    return render_template("admin/reports.html", pagination=pagination, kind=kind, status=status, search=search)


@bp.route("/reports/<kind>/<int:item_id>")
@admin_required
def report_detail(kind, item_id):
    model = MODELS.get(kind) or abort(404)
    item = db.session.get(model, item_id) or abort(404)
    matches = item.matches.order_by(Match.score.desc()).all()
    return render_template("admin/report_detail.html", item=item, kind=kind, matches=matches)


@bp.route("/reports/<kind>/<int:item_id>/action", methods=["POST"])
@admin_required
def report_action(kind, item_id):
    model = MODELS.get(kind) or abort(404)
    item = db.session.get(model, item_id) or abort(404)
    action = request.form.get("action")
    if action == "verify" and kind == "found":
        item.is_verified = True
        item.verified_by_id = current_user.id
        flash("Found report verified.", "success")
    elif action == "flag":
        item.needs_review = True
        item.review_reason = (request.form.get("reason") or "Flagged by admin as suspicious.")[:255]
        flash("Report flagged for review.", "warning")
    elif action == "clear_flag":
        item.needs_review = False
        item.review_reason = None
        item.duplicate_of_id = None
        flash("Review flag cleared.", "success")
    elif action == "close":
        if item.is_open:
            lifecycle.close_report(item, current_user, reason="closed by admin")
            notify(item.user_id, "Your report was closed by an administrator",
                   f"Your {kind} report '{item.item_name}' was closed. Contact the admin office if this is a mistake.",
                   f"/{kind}/{item.id}")
        item.needs_review = False
        flash("Report closed.", "info")
    elif action == "reopen":
        if not item.is_open:
            item.status = Status.ACTIVE
            item.closed_at = None
            if kind == "lost" and item.alert:
                item.alert.is_active = True
            db.session.commit()
            run_matching(item)
        flash("Report reopened and re-matched.", "success")
    else:
        abort(400)
    log_activity(f"admin_{action}", f"{kind.title()} #{item.id}", current_user.id)
    db.session.commit()
    nxt = request.form.get("next", "")
    if not (nxt.startswith("/") and not nxt.startswith("//")):
        nxt = url_for("admin.report_detail", kind=kind, item_id=item.id)
    return redirect(nxt)


# ---------------------------------------------------------------------------
# Matches
# ---------------------------------------------------------------------------
@bp.route("/matches")
@admin_required
def matches():
    level = request.args.get("level", "")
    q = Match.query
    if level in ("high", "possible", "low"):
        q = q.filter(Match.level == level)
    page = request.args.get("page", 1, type=int)
    pagination = q.order_by(Match.updated_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template("admin/matches.html", pagination=pagination, level=level, desk_form=HandoverForm())


@bp.route("/handover", methods=["POST"])
@admin_required
def handover_desk():
    """Security desk: the owner shows their match number and code, the admin
    checks it here before giving the item back."""
    form = HandoverForm()
    if not form.validate_on_submit() or not form.match_number.data:
        flash("Enter the match number and the owner's 4-digit code.", "danger")
        return redirect(url_for("admin.matches"))
    match = db.session.get(Match, form.match_number.data)
    if match is None:
        flash("No match with that number.", "danger")
        return redirect(url_for("admin.matches"))
    result = lifecycle.hand_over(match, current_user, form.code.data)
    db.session.commit()
    flash(*lifecycle.handover_message(result, match))
    return redirect(url_for("matches.detail", match_id=match.id) if result == "done" else url_for("admin.matches"))


@bp.route("/matches/<int:match_id>/close", methods=["POST"])
@admin_required
def close_match(match_id):
    match = db.session.get(Match, match_id) or abort(404)
    if match.status == MatchStatus.ACCEPTED and request.form.get("as") == "recovered":
        lifecycle.mark_lost_recovered(match.lost_item, match)
        flash("Case closed as recovered.", "success")
    elif match.is_active:
        lifecycle.dismiss_match(match, current_user)
        flash("Match dismissed.", "info")
    db.session.commit()
    return redirect(url_for("admin.matches"))


@bp.route("/rematch", methods=["POST"])
@admin_required
def rematch():
    n = rematch_all()
    log_activity("rematch_all", f"{n} matches created/updated", current_user.id)
    db.session.commit()
    flash(f"Matching re-run for all open reports: {n} match records created or updated.", "success")
    return redirect(request.referrer or url_for("admin.dashboard"))


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
@bp.route("/users")
@admin_required
def users():
    search = request.args.get("q", "").strip()
    q = User.query
    if search:
        q = q.filter(User.name.ilike(f"%{search}%") | User.email.ilike(f"%{search}%"))
    page = request.args.get("page", 1, type=int)
    pagination = q.order_by(User.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template("admin/users.html", pagination=pagination, search=search)


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle_user(user_id):
    user = db.session.get(User, user_id) or abort(404)
    if user.id == current_user.id:
        flash("You cannot disable your own account.", "warning")
    else:
        user.is_enabled = not user.is_enabled
        log_activity("user_" + ("enabled" if user.is_enabled else "disabled"), user.email, current_user.id)
        db.session.commit()
        flash(f"Account {'enabled' if user.is_enabled else 'disabled'}: {user.email}", "info")
    return redirect(url_for("admin.users"))


# ---------------------------------------------------------------------------
# Campus locations
# ---------------------------------------------------------------------------
@bp.route("/locations", methods=["GET", "POST"])
@admin_required
def locations():
    edit_id = request.args.get("edit", type=int)
    loc = db.session.get(CampusLocation, edit_id) if edit_id else None
    form = LocationForm(obj=loc)
    if form.validate_on_submit():
        name = form.name.data.strip()
        clash = CampusLocation.query.filter(CampusLocation.name == name).first()
        if clash and (loc is None or clash.id != loc.id):
            form.name.errors.append("A location with this name already exists.")
        else:
            if loc is None:
                loc = CampusLocation()
                db.session.add(loc)
            loc.name, loc.zone = name, form.zone.data.strip()
            loc.map_x, loc.map_y = form.map_x.data, form.map_y.data
            loc.description = (form.description.data or "").strip() or None
            log_activity("location_saved", name, current_user.id)
            db.session.commit()
            flash("Location saved.", "success")
            return redirect(url_for("admin.locations"))
    all_locs = CampusLocation.query.order_by(CampusLocation.zone, CampusLocation.name).all()
    return render_template("admin/locations.html", form=form, locations=all_locs, editing=loc)


@bp.route("/locations/<int:loc_id>/toggle", methods=["POST"])
@admin_required
def toggle_location(loc_id):
    loc = db.session.get(CampusLocation, loc_id) or abort(404)
    loc.is_active = not loc.is_active
    db.session.commit()
    flash(f"Location '{loc.name}' {'enabled' if loc.is_active else 'hidden from forms'}.", "info")
    return redirect(url_for("admin.locations"))


# ---------------------------------------------------------------------------
# Matching settings
# ---------------------------------------------------------------------------
@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    current = get_settings()
    form = SettingsForm()
    if request.method == "GET":
        for comp in COMPONENTS:
            getattr(form, f"w_{comp}").data = round(current["weights"][comp] * 100, 1)
        for key in ("high_threshold", "possible_threshold", "store_threshold", "duplicate_threshold",
                    "location_max_distance_m", "time_window_days"):
            getattr(form, key).data = int(current[key])
    if form.validate_on_submit():
        # Stored as typed (35 -> 0.35). Weights are relative: the engine
        # normalises them over the components available for each pair.
        weights = {comp: round(getattr(form, f"w_{comp}").data / 100, 4) for comp in COMPONENTS}
        save_settings({
            "weights": weights,
            "high_threshold": form.high_threshold.data,
            "possible_threshold": form.possible_threshold.data,
            "store_threshold": form.store_threshold.data,
            "duplicate_threshold": form.duplicate_threshold.data,
            "location_max_distance_m": form.location_max_distance_m.data,
            "time_window_days": form.time_window_days.data,
        })
        log_activity("settings_updated", ", ".join(f"{k}={v:.2f}" for k, v in weights.items()), current_user.id)
        db.session.commit()
        flash("Settings saved. Weights are relative and are normalised for every pair over the information "
              "available. Use 'Re-run matching' to apply them to existing reports.", "success")
        return redirect(url_for("admin.settings"))
    return render_template("admin/settings.html", form=form, current=current, ai=model_status())
