"""Potential matches and the safe claim / handover workflow."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..decorators import student_required
from ..extensions import db
from ..forms import ClaimForm, MessageForm
from ..services.queries import user_matches_query
from ..models import Match, MatchMessage, MatchStatus
from ..services import lifecycle
from ..services.notifications import notify

bp = Blueprint("matches", __name__, url_prefix="/matches")


def _get_match(match_id):
    match = db.session.get(Match, match_id)
    if match is None:
        abort(404)
    if not match.involves(current_user):
        abort(403)
    if not current_user.is_admin and match.level not in ("high", "possible"):
        abort(404)
    return match


def _role(match):
    if current_user.id == match.lost_item.user_id:
        return "owner"
    if current_user.id == match.found_item.user_id:
        return "finder"
    return "admin"


@bp.route("/")
@student_required
def list_matches():
    show = request.args.get("show", "active")
    statuses = MatchStatus.ACTIVE if show == "active" else None
    matches = user_matches_query(current_user, statuses=statuses).order_by(Match.score.desc()).all()
    return render_template("matches/list.html", matches=matches, show=show)


@bp.route("/<int:match_id>")
@login_required
def detail(match_id):
    match = _get_match(match_id)
    return render_template("matches/detail.html", match=match, role=_role(match),
                           claim_form=ClaimForm(), message_form=MessageForm())


@bp.route("/<int:match_id>/claim", methods=["POST"])
@student_required
def claim(match_id):
    match = _get_match(match_id)
    if _role(match) != "owner":
        abort(403)
    form = ClaimForm()
    if match.status != MatchStatus.SUGGESTED:
        flash("A claim cannot be sent for this match in its current state.", "warning")
    elif form.validate_on_submit():
        lifecycle.request_claim(match, current_user, form.proof.data.strip())
        db.session.commit()
        flash("Claim request sent. The finder will review your proof of ownership.", "success")
    else:
        flash("Please describe a detail that proves the item is yours (at least 5 characters).", "danger")
    return redirect(url_for("matches.detail", match_id=match.id))


@bp.route("/<int:match_id>/respond", methods=["POST"])
@student_required
def respond(match_id):
    match = _get_match(match_id)
    if _role(match) != "finder":
        abort(403)
    if match.status != MatchStatus.CLAIM_REQUESTED:
        flash("There is no pending claim to respond to.", "warning")
        return redirect(url_for("matches.detail", match_id=match.id))
    decision = request.form.get("decision")
    if decision not in ("accept", "reject"):
        abort(400)
    lifecycle.respond_to_claim(match, current_user, accept=(decision == "accept"))
    db.session.commit()
    flash("Claim accepted — arrange the handover using the messages below." if decision == "accept"
          else "Claim rejected. The owner has been informed.", "success" if decision == "accept" else "info")
    return redirect(url_for("matches.detail", match_id=match.id))


@bp.route("/<int:match_id>/message", methods=["POST"])
@student_required
def message(match_id):
    match = _get_match(match_id)
    role = _role(match)
    if role not in ("owner", "finder"):
        abort(403)
    if match.status not in (MatchStatus.CLAIM_REQUESTED, MatchStatus.ACCEPTED):
        flash("Messages are available once a claim has been made.", "warning")
        return redirect(url_for("matches.detail", match_id=match.id))
    form = MessageForm()
    if form.validate_on_submit():
        db.session.add(MatchMessage(match_id=match.id, sender_id=current_user.id, body=form.body.data.strip()))
        other = match.found_item.user_id if role == "owner" else match.lost_item.user_id
        notify(other, "New message about a match",
               f"The {role} sent a message about '{match.lost_item.item_name}'.",
               f"/matches/{match.id}", kind="claim")
        db.session.commit()
    else:
        flash("Message cannot be empty (max 1000 characters).", "danger")
    return redirect(url_for("matches.detail", match_id=match.id) + "#messages")


@bp.route("/<int:match_id>/dismiss", methods=["POST"])
@student_required
def dismiss(match_id):
    match = _get_match(match_id)
    if _role(match) not in ("owner", "finder"):
        abort(403)
    if match.status == MatchStatus.SUGGESTED:
        lifecycle.dismiss_match(match, current_user)
        db.session.commit()
        flash("Match dismissed. We will keep looking for better matches.", "info")
    return redirect(url_for("matches.list_matches"))


@bp.route("/<int:match_id>/complete", methods=["POST"])
@student_required
def complete(match_id):
    match = _get_match(match_id)
    if _role(match) != "owner":
        abort(403)
    if match.status != MatchStatus.ACCEPTED:
        flash("You can confirm recovery after the finder accepts your claim.", "warning")
    else:
        lifecycle.mark_lost_recovered(match.lost_item, match)
        db.session.commit()
        flash("Item marked as recovered. Glad you got it back!", "success")
    return redirect(url_for("matches.detail", match_id=match.id))
