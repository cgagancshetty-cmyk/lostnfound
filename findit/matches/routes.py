"""Potential matches and the safe claim / handover workflow."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..decorators import student_required
from ..extensions import db
from ..forms import ClaimForm, MessageForm
from ..services.queries import user_matches_query
from ..models import FoundItem, Match, MatchMessage, MatchStatus
from ..services import lifecycle, verification
from ..services.notifications import notify

bp = Blueprint("matches", __name__, url_prefix="/matches")


def _get_match(match_id):
    match = db.session.get(Match, match_id)
    if match is None:
        abort(404)
    if not match.involves(current_user):
        abort(403)
    if (not current_user.is_admin and match.level not in ("high", "possible")
            and match.status == MatchStatus.SUGGESTED):
        abort(404)      # low pairs are only shown once someone claimed from search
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
    role = _role(match)
    if role == "owner" and match.status == MatchStatus.SUGGESTED:
        verification.auto_check(match)        # the lost report may already prove it
        db.session.commit()
    # the owner's ownership check (shown to the owner, and to the finder once claimed)
    check = verification.get_check(match.found_item, match.lost_item.user)
    return render_template("matches/detail.html", match=match, role=role, check=check,
                           attempts_left=verification.attempts_left(check),
                           has_secret=verification.has_secret_details(match.found_item),
                           claim_form=ClaimForm(), message_form=MessageForm())


CLAIM_MESSAGES = {
    "verified": ("Details verified! The photo is now visible and your claim was sent to the finder.", "success"),
    "cannot_check": ("Claim sent. This item has no hidden details FindIT could check, so the finder will compare "
                     "your description with the item and decide.", "info"),
    "not_verified": ("Your claim was sent to the finder, marked as not verified. The finder will decide.", "warning"),
    "locked": ("Your claim was sent to the finder, marked as not verified. The finder will decide.", "warning"),
    "already_claimed": ("You have already sent a claim for this item.", "info"),
}


def _flash_claim(status, check):
    if status == "not_verified" and verification.attempts_left(check) > 0:
        left = verification.attempts_left(check)
        flash(f"That description does not match the hidden details of this item. "
              f"{left} attempt{'s' if left != 1 else ''} left.", "danger")
    else:
        flash(*CLAIM_MESSAGES[status])


@bp.route("/<int:match_id>/claim", methods=["POST"])
@student_required
def claim(match_id):
    match = _get_match(match_id)
    if _role(match) != "owner":
        abort(403)
    form = ClaimForm()
    if match.status != MatchStatus.SUGGESTED:
        flash("A claim cannot be sent for this match in its current state.", "warning")
    elif verification.daily_limit_reached(current_user):
        flash("Too many descriptions did not match today. Please try again tomorrow.", "danger")
    elif form.validate_on_submit():
        status = verification.submit_claim(match, current_user, form.proof.data.strip())
        db.session.commit()
        _flash_claim(status, verification.get_check(match.found_item, current_user))
    else:
        flash("Please describe your item (5 to 400 characters).", "danger")
    return redirect(url_for("matches.detail", match_id=match.id))


# ---------------------------------------------------------------------------
# Smart search: find a found item, then prove it is yours
# ---------------------------------------------------------------------------
@bp.route("/search")
@student_required
def search():
    query = request.args.get("q", "").strip()[:100]
    categories, items = verification.search_found_items(query, current_user) if query else ([], [])
    return render_template("matches/search.html", query=query, categories=categories, items=items)


@bp.route("/search/found/<int:item_id>", methods=["GET", "POST"])
@student_required
def claim_from_search(item_id):
    found = db.session.get(FoundItem, item_id)
    if found is None or not found.is_open or found.user_id == current_user.id:
        abort(404)
    existing = verification.existing_claim(found, current_user)
    if existing is not None and existing.status != MatchStatus.SUGGESTED:
        return redirect(url_for("matches.detail", match_id=existing.id))
    form = ClaimForm()
    if request.method == "POST":
        if verification.daily_limit_reached(current_user):
            flash("Too many descriptions did not match today. Please try again tomorrow.", "danger")
        elif form.validate_on_submit():
            status, match = verification.claim_found_item(found, current_user, form.proof.data.strip())
            db.session.commit()
            _flash_claim(status, verification.get_check(found, current_user))
            if match is not None:
                return redirect(url_for("matches.detail", match_id=match.id))
        else:
            flash("Please describe your item (5 to 400 characters).", "danger")
        return redirect(url_for("matches.claim_from_search", item_id=found.id))
    check = verification.get_check(found, current_user)
    return render_template("matches/claim_search.html", found=found, form=form,
                           attempts_left=verification.attempts_left(check),
                           has_secret=verification.has_secret_details(found))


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
