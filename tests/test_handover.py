"""Safe handover code and search by photo.

Handover: when the finder accepts a claim, the owner gets a one-time 4-digit
code that the finder (or an admin at the security desk) checks before giving
the item back. Photo search: a student's own photo ranks found items by how
similar they look, without ever showing the found photos.
"""
import os

from findit.extensions import db
from findit.models import ActivityLog, FoundItem, Match, MatchStatus, Notification, Status
from findit.services import lifecycle, verification
from tests.conftest import found_form, login, logout, make_user, photo_file
from tests.test_verification import _keys_lost_then_found


def _accepted_match(client):
    """Owner proves the keys are theirs, finder accepts the claim."""
    _keys_lost_then_found(client)
    match = Match.query.one()
    login(client, "owner@college.edu")
    client.post(f"/matches/{match.id}/claim", data={"proof": "My keys have a spiderman keychain"})
    logout(client)
    login(client, "finder@college.edu")
    client.post(f"/matches/{match.id}/respond", data={"decision": "accept"})
    logout(client)
    db.session.refresh(match)
    return match


def test_accepting_a_claim_creates_a_code_only_the_owner_sees(client):
    match = _accepted_match(client)
    assert match.status == MatchStatus.ACCEPTED
    code = match.handover_code
    assert code and len(code) == 4 and code.isdigit()
    # the code is never put in a notification
    assert all(code not in n.message for n in Notification.query.all())

    login(client, "owner@college.edu")
    page = client.get(f"/matches/{match.id}").data.decode()
    assert code in page and "Your handover code" in page
    # the owner cannot confirm their own code
    assert client.post(f"/matches/{match.id}/handover", data={"code": code}).status_code == 403
    logout(client)

    login(client, "finder@college.edu")
    page = client.get(f"/matches/{match.id}").data.decode()
    assert "Check code" in page and code not in page


def test_finder_checks_the_code_before_handing_over(client):
    match = _accepted_match(client)
    code = match.handover_code
    wrong = "0000" if code != "0000" else "1111"
    login(client, "finder@college.edu")
    r = client.post(f"/matches/{match.id}/handover", data={"code": wrong}, follow_redirects=True)
    assert b"not correct" in r.data and b"4 attempts left" in r.data
    assert match.status == MatchStatus.ACCEPTED and match.handover_attempts == 1
    r = client.post(f"/matches/{match.id}/handover", data={"code": "12a"}, follow_redirects=True)
    assert b"4-digit code" in r.data and match.handover_attempts == 1      # bad format is not an attempt

    r = client.post(f"/matches/{match.id}/handover", data={"code": code}, follow_redirects=True)
    assert b"handed over to its owner" in r.data
    db.session.refresh(match)
    assert match.status == MatchStatus.COMPLETED
    assert match.handed_over_by.email == "finder@college.edu" and match.handed_over_at is not None
    assert match.handover_code is None                                      # one-time code
    assert match.lost_item.status == Status.RECOVERED and match.found_item.status == Status.RECOVERED
    assert ActivityLog.query.filter_by(action="item_handed_over").count() == 1
    assert b"Handover code checked" in client.get(f"/matches/{match.id}").data


def test_too_many_wrong_codes_lock_until_owner_makes_a_new_one(client):
    match = _accepted_match(client)
    old = match.handover_code
    wrong = "0000" if old != "0000" else "1111"
    login(client, "finder@college.edu")
    for _ in range(lifecycle.HANDOVER_MAX_ATTEMPTS):
        client.post(f"/matches/{match.id}/handover", data={"code": wrong})
    assert lifecycle.handover_locked(match)
    # even the right code no longer works
    r = client.post(f"/matches/{match.id}/handover", data={"code": old}, follow_redirects=True)
    assert b"Too many wrong codes" in r.data and match.status == MatchStatus.ACCEPTED
    assert Notification.query.filter_by(user_id=match.lost_item.user_id, title="Handover code locked").count() == 1
    logout(client)

    login(client, "owner@college.edu")
    r = client.post(f"/matches/{match.id}/new-code", follow_redirects=True)
    assert b"New handover code created" in r.data
    db.session.refresh(match)
    assert not lifecycle.handover_locked(match) and match.handover_code
    logout(client)
    login(client, "finder@college.edu")
    client.post(f"/matches/{match.id}/handover", data={"code": match.handover_code})
    assert match.status == MatchStatus.COMPLETED


def test_security_desk_checks_the_code(client):
    match = _accepted_match(client)
    make_user("admin@college.edu", role="admin", password="Admin12345")
    login(client, "admin@college.edu", password="Admin12345", admin=True)
    assert b"Handover desk" in client.get("/admin/matches").data
    r = client.post("/admin/handover", data={"match_number": 999, "code": "1234"}, follow_redirects=True)
    assert b"No match with that number" in r.data
    r = client.post("/admin/handover", data={"match_number": match.id, "code": match.handover_code},
                    follow_redirects=True)
    assert b"handed over to its owner" in r.data and b"by the security desk" in r.data
    assert match.status == MatchStatus.COMPLETED and match.handed_over_by.is_admin
    # a finished match cannot be handed over twice
    assert lifecycle.hand_over(match, match.handed_over_by, "1234") == "not_accepted"


def test_owner_can_still_confirm_recovery_and_old_matches_get_a_code(client):
    match = _accepted_match(client)
    match.handover_code = None          # accepted before handover codes existed
    db.session.commit()
    login(client, "owner@college.edu")
    client.get(f"/matches/{match.id}")
    assert match.handover_code
    client.post(f"/matches/{match.id}/complete")
    assert match.status == MatchStatus.COMPLETED and match.handed_over_at is None


# ---------------------------------------------------------------------------
# Search by photo
# ---------------------------------------------------------------------------
def _found_items(client):
    make_user("finder@college.edu", name="Fred Finder")
    make_user("seeker@college.edu", name="Sam Seeker")
    login(client, "finder@college.edu")
    for kind, category in (("calculator", "calculator"), ("bottle", "water_bottle"), ("wallet", "wallet")):
        client.post("/found/new", data=found_form(category=category, item_name=f"Found {kind}", colour="blue",
                                                  description=f"A {kind} left behind",
                                                  photo=photo_file(kind, variant=0, seed=3)),
                    content_type="multipart/form-data")
    client.post("/found/new", data=found_form(category="water_bottle", item_name="Steel bottle", colour="blue",
                                              description="Blue steel water bottle, no photo taken"),
                content_type="multipart/form-data")
    logout(client)
    assert FoundItem.query.count() == 4


def test_photo_search_ranks_similar_items_first_without_showing_photos(client, app):
    _found_items(client)
    login(client, "seeker@college.edu")
    uploads = app.config["UPLOAD_FOLDER"]
    before = sorted(os.listdir(uploads))
    # a different photo (other background, position, scale) of the same kind of bottle
    r = client.post("/matches/search", data={"q": "", "photo": photo_file("bottle", variant=2, seed=9)},
                    content_type="multipart/form-data")
    page = r.data.decode()
    assert r.status_code == 200
    bottle = FoundItem.query.filter_by(item_name="Found bottle").one()
    links = [f"/matches/search/found/{f.id}" for f in FoundItem.query.all()]
    order = sorted((page.index(link), link) for link in links if link in page)
    assert order[0][1] == f"/matches/search/found/{bottle.id}"            # the bottle is ranked first
    assert "/uploads/" not in page and "Found bottle" not in page         # no photos or names leak
    assert sorted(os.listdir(uploads)) == before                          # the search photo is not saved

    # the same search, narrowed by words
    r = client.post("/matches/search", data={"q": "water bottle", "photo": photo_file("bottle", variant=2, seed=9)},
                    content_type="multipart/form-data")
    page = r.data.decode()
    assert "Water Bottle" in page and "Calculator" not in page.split("Showing found items in:")[1]


def test_photo_search_service_labels_and_bad_files(client):
    _found_items(client)
    seeker = make_user("x@college.edu")
    from findit.ai.image_processing import open_image
    img = open_image(photo_file("bottle", variant=0, seed=3)[0])          # the very same photo
    categories, results = verification.search_by_photo(img, "", seeker)
    assert results[0][0].item_name == "Found bottle" and results[0][1] == "Looks very similar"
    assert results[-1][1] is None                                         # the item without a photo comes last
    assert verification.photo_label(None) is None and verification.photo_label(0.1) is None
    assert verification.photo_label(0.5) == "Looks similar"

    login(client, "seeker@college.edu")
    r = client.post("/matches/search", data={"q": "", "photo": (photo_file()[0], "notes.txt")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"Images only" in r.data
    r = client.post("/matches/search", data={"q": "bottle"}, content_type="multipart/form-data")
    assert r.status_code == 302 and "q=bottle" in r.headers["Location"]      # no photo: plain word search
