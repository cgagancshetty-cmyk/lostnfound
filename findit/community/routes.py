"""Community alerts and anonymous sighting reports."""
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..decorators import student_required
from ..extensions import db
from ..forms import SightingForm
from ..models import CATEGORIES, CampusLocation, CommunityAlert, Sighting
from ..services.queries import location_choices
from ..services.notifications import log_activity, notify

bp = Blueprint("community", __name__, url_prefix="/alerts")


@bp.route("/")
@student_required
def alerts():
    category = request.args.get("category", "")
    q = CommunityAlert.query.filter_by(is_active=True)
    if category:
        q = q.filter_by(category=category)
    form = SightingForm()
    form.location_id.choices = location_choices()
    form.seen_at.data = datetime.now().replace(second=0, microsecond=0)
    return render_template("community/alerts.html", alerts=q.order_by(CommunityAlert.created_at.desc()).all(),
                           categories=CATEGORIES, category=category, form=form)


@bp.route("/<int:alert_id>/sighting", methods=["POST"])
@student_required
def report_sighting(alert_id):
    alert = db.session.get(CommunityAlert, alert_id)
    if alert is None or not alert.is_active:
        abort(404)
    if alert.lost_item.user_id == current_user.id:
        flash("This is your own alert.", "info")
        return redirect(url_for("community.alerts"))
    form = SightingForm()
    form.location_id.choices = location_choices()
    if form.validate_on_submit() and form.location_id.data:
        loc = db.session.get(CampusLocation, form.location_id.data)
        db.session.add(Sighting(alert_id=alert.id, reporter_id=current_user.id, location_id=loc.id if loc else None,
                                seen_at=form.seen_at.data, note=form.note.data.strip()))
        # The owner is told WHERE and WHEN — not who reported it.
        notify(alert.lost_item.user_id, "Possible sighting of your lost item",
               f"A community member may have seen your '{alert.lost_item.item_name}' near "
               f"{loc.name if loc else 'campus'} ({form.seen_at.data:%d %b, %I:%M %p}): {form.note.data.strip()[:150]}",
               f"/lost/{alert.lost_item_id}", kind="sighting")
        log_activity("sighting_reported", f"Alert #{alert.id}", current_user.id)
        db.session.commit()
        flash("Thanks! The owner has been notified anonymously. If you have the item, please also submit a "
              "found report.", "success")
    else:
        flash("Please fill in where, when and what you saw.", "danger")
    return redirect(url_for("community.alerts"))
