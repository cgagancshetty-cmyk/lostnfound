"""Landing page, student dashboard, notifications and protected photo serving."""
from flask import Blueprint, abort, current_app, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required

from ..decorators import student_required
from ..extensions import db
from ..models import CommunityAlert, FoundItem, LostItem, Match, Notification, Status
from ..services.queries import user_matches_query
from ..services.verification import can_see_found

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


def photo_to_send(user, filename):
    """Which stored file this user may see for a photo name, or None.

    * lost photos: the owner, admins and the finder of a matched item;
    * found photos: the finder and admins see the original; a student who
      proved ownership (or whose claim was accepted) sees the copy with any
      text blurred; nobody else sees it at all.
    """
    lost = LostItem.query.filter_by(image_filename=filename).first()
    if lost:
        if user.is_admin or lost.user_id == user.id:
            return filename
        matched = lost.matches.join(FoundItem).filter(FoundItem.user_id == user.id).count() > 0
        return filename if matched else None
    found = FoundItem.query.filter_by(image_filename=filename).first()
    if found:
        if user.is_admin or found.user_id == user.id:
            return filename
        if not can_see_found(found, user):
            return None
        if found.ocr_text:     # text on the photo: only ever the blurred copy
            return found.blurred_filename or None
        return filename
    return None


@bp.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    if "/" in filename or "\\" in filename:
        abort(404)
    to_send = photo_to_send(current_user, filename)
    if to_send is None:
        abort(404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], to_send)
