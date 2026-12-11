"""Landing page, student dashboard, notifications and protected photo serving."""
from flask import Blueprint, abort, current_app, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required

from ..decorators import student_required
from ..extensions import db
from ..models import CommunityAlert, FoundItem, LostItem, Match, Notification, Status
from ..services.queries import user_matches_query

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    stats = {
        "lost": LostItem.query.count(),
        "found": FoundItem.query.count(),
        "recovered": LostItem.query.filter_by(status=Status.RECOVERED).count(),
        "alerts": CommunityAlert.query.filter_by(is_active=True).count(),
    }
    return render_template("main/index.html", stats=stats)


@bp.route("/dashboard")
@student_required
def dashboard():
    lost_q = current_user.lost_items
    found_q = current_user.found_items
    stats = {
        "lost": lost_q.count(),
        "found": found_q.count(),
        "matches": user_matches_query(current_user).count(),
        "recovered": lost_q.filter_by(status=Status.RECOVERED).count()
                     + found_q.filter_by(status=Status.RECOVERED).count(),
        "active": lost_q.filter(LostItem.status.in_(Status.OPEN)).count()
                  + found_q.filter(FoundItem.status.in_(Status.OPEN)).count(),
    }
    return render_template(
        "main/dashboard.html", stats=stats,
        lost_items=lost_q.order_by(LostItem.created_at.desc()).limit(5).all(),
        found_items=found_q.order_by(FoundItem.created_at.desc()).limit(5).all(),
        matches=user_matches_query(current_user).order_by(Match.score.desc()).limit(4).all(),
        alerts=CommunityAlert.query.join(LostItem).filter(CommunityAlert.is_active.is_(True),
                                                         LostItem.user_id != current_user.id)
                .order_by(CommunityAlert.created_at.desc()).limit(4).all(),
        notifications=current_user.notifications.order_by(Notification.created_at.desc()).limit(5).all(),
    )


@bp.route("/notifications")
@login_required
def notifications():
    page = request.args.get("page", 1, type=int)
    pagination = (current_user.notifications.order_by(Notification.created_at.desc())
                  .paginate(page=page, per_page=20, error_out=False))
    return render_template("main/notifications.html", pagination=pagination)


@bp.route("/notifications/<int:note_id>/open", methods=["POST"])
@login_required
def open_notification(note_id):
    note = db.session.get(Notification, note_id)
    if note is None or note.user_id != current_user.id:
        abort(404)
    note.is_read = True
    db.session.commit()
    link = note.link if note.link and note.link.startswith("/") else url_for("main.notifications")
    return redirect(link)


@bp.route("/notifications/read-all", methods=["POST"])
@login_required
def read_all_notifications():
    current_user.notifications.filter_by(is_read=False).update({"is_read": True})
    db.session.commit()
    return redirect(url_for("main.notifications"))


def can_view_photo(user, filename):
    """Photos are private: visible to the reporter, admins, and the other
    party of a match involving that report."""
    if user.is_admin:
        return True
    lost = LostItem.query.filter_by(image_filename=filename).first()
    if lost:
        if lost.user_id == user.id:
            return True
        return lost.matches.join(FoundItem).filter(FoundItem.user_id == user.id).count() > 0
    found = FoundItem.query.filter_by(image_filename=filename).first()
    if found:
        if found.user_id == user.id:
            return True
        return found.matches.join(LostItem).filter(LostItem.user_id == user.id).count() > 0
    return False


@bp.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    if "/" in filename or "\\" in filename or not can_view_photo(current_user, filename):
        abort(404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)
