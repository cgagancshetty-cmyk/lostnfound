"""End-to-end workflows: automatic matching, notifications, duplicate
prevention, community alerts and sightings, claim → recovery, admin tools.
(Spec tests 8, 9, 10, 12 and NOTIF-*, ALERT-*, DASH-*.)"""
from findit.ai import text_processing
from findit.models import (ActivityLog, CommunityAlert, FoundItem, LostItem, Match, MatchMessage, MatchStatus,
                           Notification, Sighting, Status, User)
from findit.services.matching_service import rematch_all, run_matching
from tests.conftest import FakeSemanticEncoder, found_form, loc, login, logout, lost_form, make_user, photo_file


def _lost_then_found(client, with_photos=True):
    make_user("owner@college.edu", name="Olivia Owner")
    make_user("finder@college.edu", name="Fred Finder")
    login(client, "owner@college.edu")
    extra = {"photo": photo_file("earbuds", 0, 1)} if with_photos else {}
    client.post("/lost/new", data=lost_form(**extra), content_type="multipart/form-data")
    logout(client)
    login(client, "finder@college.edu")
    extra = {"photo": photo_file("earbuds", 1, 2)} if with_photos else {}
    r = client.post("/found/new", data=found_form(**extra), content_type="multipart/form-data",
                    follow_redirects=True)
    return r


def test_found_report_automatically_matches_active_lost_report(client):
    r = _lost_then_found(client)
    assert b"matches 1 lost-item report" in r.data              # FOUND-4
    match = Match.query.one()
    assert match.level == "high" and match.score >= 80
    assert match.image_score is not None and match.text_score > 0.5
    assert match.lost_item.status == Status.POTENTIAL_MATCH
    assert match.found_item.status == Status.POTENTIAL_MATCH
    assert "Same category." in [x["text"] for x in match.reasons]


def test_matching_without_photos_still_works(client):
    _lost_then_found(client, with_photos=False)
    match = Match.query.one()
    assert match.image_score is None and match.level == "high"   # weights redistributed


def test_lost_report_without_location_still_matches(client):
    """The owner may not know where on campus it was lost: location is optional
    and simply left out of the score (weights re-normalised)."""
    make_user("owner@college.edu", name="Olivia Owner")
    make_user("finder@college.edu", name="Fred Finder")
    login(client, "owner@college.edu")
    page = client.get("/lost/new").data.decode()
    assert "Not sure – somewhere on campus" in page
    r = client.post("/lost/new", data=lost_form(location_id="0"), content_type="multipart/form-data",
                    follow_redirects=True)
    lost = LostItem.query.one()
    assert lost.location_id is None and lost.location_name == "Somewhere on campus (not sure where)"
    assert "missing on campus" in CommunityAlert.query.one().title
    assert b"Somewhere on campus" in client.get(f"/lost/{lost.id}").data
    logout(client)
    login(client, "finder@college.edu")
    client.post("/found/new", data=found_form(), content_type="multipart/form-data")
    match = Match.query.one()
    assert match.location_score is None and match.level == "high"
    assert "Location left out: the owner is not sure where it was lost." in [x["text"] for x in match.reasons]


def test_high_match_notifies_owner_and_finder_once(client):
    _lost_then_found(client)
    owner = User.query.filter_by(email="owner@college.edu").one()
    finder = User.query.filter_by(email="finder@college.edu").one()
    assert Notification.query.filter_by(user_id=owner.id, kind="match").count() == 1
    assert Notification.query.filter_by(user_id=finder.id, kind="match").count() == 1
    note = Notification.query.filter_by(user_id=owner.id).one()
    assert "similarity score" in note.message
    # re-running matching must not duplicate the match or the notification (spec test 8, NOTIF-2)
    run_matching(LostItem.query.one())
    rematch_all()
    assert Match.query.count() == 1
    assert Notification.query.filter_by(kind="match").count() == 2


def test_duplicate_match_rows_prevented_by_unique_constraint(db, client):
    _lost_then_found(client)
    m = Match.query.one()
    db.session.add(Match(lost_item_id=m.lost_item_id, found_item_id=m.found_item_id, score=1, level="low"))
    try:
        db.session.commit()
        raised = False
    except Exception:
        db.session.rollback()
        raised = True
    assert raised


def test_notifications_page_and_mark_read(client):
    _lost_then_found(client)
    r = client.get("/notifications")
    assert b"An owner may be looking" in r.data
    note = Notification.query.filter_by(kind="match").filter(Notification.title.like("An owner%")).one()
    r = client.post(f"/notifications/{note.id}/open")
    assert r.status_code == 302 and r.headers["Location"].startswith("/matches/")
    assert Notification.query.get(note.id).is_read
    client.post("/notifications/read-all")
    finder = User.query.filter_by(email="finder@college.edu").one()
    assert finder.unread_notification_count() == 0
    other = Notification.query.filter(Notification.user_id != finder.id).first()
    assert client.post(f"/notifications/{other.id}/open").status_code == 404


def test_full_claim_and_recovery_workflow(client):
    _lost_then_found(client)
    match = Match.query.one()
    # finder sees the match but not the owner's name, e-mail or private details
    page = client.get(f"/matches/{match.id}").data
    assert b"Olivia" not in page and b"owner@college.edu" not in page and b"Initials AS" not in page
    assert client.post(f"/matches/{match.id}/claim", data={"proof": "x" * 10}).status_code == 403

    logout(client)
    login(client, "owner@college.edu")
    assert b"Fred" not in client.get(f"/matches/{match.id}").data
    client.post(f"/matches/{match.id}/claim", data={"proof": "My initials AS are written inside the lid"})
    match = Match.query.one()
    assert match.status == MatchStatus.CLAIM_REQUESTED
    assert match.lost_item.status == Status.UNDER_VERIFICATION
    assert client.post(f"/matches/{match.id}/complete", follow_redirects=True).status_code == 200
    assert Match.query.one().status == MatchStatus.CLAIM_REQUESTED      # cannot complete before acceptance

    logout(client)
    login(client, "finder@college.edu")
    assert b"initials AS" in client.get(f"/matches/{match.id}").data     # finder sees the proof
    client.post(f"/matches/{match.id}/respond", data={"decision": "accept"})
    client.post(f"/matches/{match.id}/message", data={"body": "Meet at the library desk at 4pm"})
    assert Match.query.one().status == MatchStatus.ACCEPTED
    assert MatchMessage.query.count() == 1

    logout(client)
    login(client, "owner@college.edu")
    assert b"library desk" in client.get(f"/matches/{match.id}").data
    client.post(f"/matches/{match.id}/complete")
    match = Match.query.one()
    assert match.status == MatchStatus.COMPLETED
    assert match.lost_item.status == Status.RECOVERED and match.found_item.status == Status.RECOVERED
    assert match.lost_item.alert.is_active is False                    # ALERT-4
    finder = User.query.filter_by(email="finder@college.edu").one()
    assert Notification.query.filter_by(user_id=finder.id, kind="recovered").count() == 1
    assert b"Recovered / returned" in client.get("/dashboard").data


def test_rejected_claim_returns_reports_to_open_state(client):
    _lost_then_found(client)
    match = Match.query.one()
    logout(client)
    login(client, "owner@college.edu")
    client.post(f"/matches/{match.id}/claim", data={"proof": "Sticker inside"})
    logout(client)
    login(client, "finder@college.edu")
    client.post(f"/matches/{match.id}/respond", data={"decision": "reject"})
    match = Match.query.one()
    assert match.status == MatchStatus.REJECTED
    assert match.lost_item.status == Status.ACTIVE and match.lost_item.is_open


def test_dismiss_match(client):
    _lost_then_found(client)
    match = Match.query.one()
    client.post(f"/matches/{match.id}/dismiss")
    assert Match.query.one().status == MatchStatus.DISMISSED
    assert b"No matches yet" in client.get("/matches/").data


def test_strangers_cannot_see_match(client):
    _lost_then_found(client)
    make_user("stranger@college.edu")
    logout(client)
    login(client, "stranger@college.edu")
    assert client.get(f"/matches/{Match.query.one().id}").status_code == 403


def test_recovering_lost_item_directly(client):
    _lost_then_found(client)
    logout(client)
    login(client, "owner@college.edu")
    lost = LostItem.query.one()
    client.post(f"/lost/{lost.id}/recovered")
    lost = LostItem.query.one()
    assert lost.status == Status.RECOVERED
    assert Match.query.one().status == MatchStatus.DISMISSED
    assert FoundItem.query.one().status == Status.ACTIVE      # finder's report released


def test_community_alert_sighting_and_found_from_alert(client):
    make_user("owner@college.edu")
    make_user("helper@college.edu")
    login(client, "owner@college.edu")
    client.post("/lost/new", data=lost_form())
    alert = CommunityAlert.query.one()
    assert b"This is your alert" in client.get("/alerts/").data
    logout(client)

    login(client, "helper@college.edu")
    page = client.get("/alerts/").data
    assert b"Black wireless earbuds" in page or b"Wireless earbuds" in page
    assert b"owner@college.edu" not in page and b"Initials AS" not in page
    assert b"Earphones" in client.get("/alerts/?category=earphones").data
    client.post(f"/alerts/{alert.id}/sighting", data={"location_id": loc("Central Library").id,
                                                     "seen_at": "2026-01-01T10:00", "note": "Saw black earbuds on a bench"})
    assert Sighting.query.count() == 1
    owner = User.query.filter_by(email="owner@college.edu").one()
    sighting_note = Notification.query.filter_by(user_id=owner.id, kind="sighting").one()
    assert "community member" in sighting_note.message and "helper" not in sighting_note.message
    assert Match.query.count() == 0                                  # a sighting is not a claim
    r = client.get(f"/found/new?alert={alert.id}")
    assert b"Responding to community alert" in r.data
    client.post("/found/new", data=found_form(alert_id=alert.id))
    found = FoundItem.query.one()
    assert found.source_alert_id == alert.id
    assert Match.query.count() == 1                                  # ALERT-3 automatic matching

    logout(client)
    login(client, "owner@college.edu")
    assert b"Saw black earbuds" in client.get(f"/lost/{LostItem.query.one().id}").data


def test_duplicate_report_flagged_for_admin(client):
    make_user("a@college.edu")
    make_user("b@college.edu")
    login(client, "a@college.edu")
    client.post("/found/new", data=found_form())
    logout(client)
    login(client, "b@college.edu")
    client.post("/found/new", data=found_form())
    second = FoundItem.query.order_by(FoundItem.id.desc()).first()
    assert second.needs_review and "duplicate" in second.review_reason.lower()   # DASH-4


def test_semantic_encoder_path_caches_embeddings(client):
    """With a semantic text model the embeddings are stored on the report and reused."""
    text_processing.set_text_encoder(FakeSemanticEncoder())
    try:
        _lost_then_found(client, with_photos=False)
        lost = LostItem.query.one()
        assert lost.text_embedding_model == "semantic:fake-semantic"
        assert lost.get_text_embedding().shape == (8,)
        assert Match.query.one().text_score > 0.8
    finally:
        text_processing.set_text_encoder(text_processing.TextEncoder(enabled=False))


# --------------------------------------------------------------------------- admin
def _admin(client):
    make_user("admin@college.edu", role="admin")
    logout(client)
    login(client, "admin@college.edu", admin=True)


def test_admin_dashboard_and_report_actions(client):
    _lost_then_found(client)
    _admin(client)
    r = client.get("/admin/")
    assert b"Registered students" in r.data and b"monthlyChart" in r.data and b"AI engine status" in r.data
    found = FoundItem.query.one()
    assert client.get(f"/admin/reports/found/{found.id}").status_code == 200
    client.post(f"/admin/reports/found/{found.id}/action", data={"action": "verify"})
    assert FoundItem.query.one().is_verified
    client.post(f"/admin/reports/found/{found.id}/action", data={"action": "flag", "reason": "Spam"})
    assert FoundItem.query.one().needs_review
    assert b"Spam" in client.get("/admin/reports?kind=found&review=1").data
    client.post(f"/admin/reports/found/{found.id}/action", data={"action": "clear_flag"})
    assert not FoundItem.query.one().needs_review
    lost = LostItem.query.one()
    client.post(f"/admin/reports/lost/{lost.id}/action", data={"action": "close"})
    assert LostItem.query.one().status == Status.CLOSED
    client.post(f"/admin/reports/lost/{lost.id}/action", data={"action": "reopen"})
    assert LostItem.query.one().is_open
    assert client.post(f"/admin/reports/lost/{lost.id}/action", data={"action": "bogus"}).status_code == 400
    assert b"earbuds" in client.get("/admin/reports?kind=lost&q=earbuds").data
    assert client.get("/admin/matches?level=high").status_code == 200
    assert ActivityLog.query.filter(ActivityLog.action.like("admin_%")).count() >= 5


def test_admin_close_match_and_rematch(client):
    _lost_then_found(client)
    _admin(client)
    match = Match.query.one()
    client.post(f"/admin/matches/{match.id}/close")
    assert Match.query.one().status == MatchStatus.DISMISSED
    r = client.post("/admin/rematch", follow_redirects=True)
    assert b"Matching re-run" in r.data
    assert admin_view_of_match(client, match.id) == 200


def admin_view_of_match(client, match_id):
    return client.get(f"/matches/{match_id}").status_code


def test_admin_users_locations_settings(client):
    student = make_user("s@college.edu")
    _admin(client)
    assert b"s@college.edu" in client.get("/admin/users?q=s@").data
    client.post(f"/admin/users/{student.id}/toggle")
    assert not User.query.get(student.id).is_enabled
    admin = User.query.filter_by(email="admin@college.edu").one()
    client.post(f"/admin/users/{admin.id}/toggle")
    assert User.query.get(admin.id).is_enabled           # cannot disable yourself

    client.post("/admin/locations", data={"name": "New Block", "zone": "Academic"})
    from findit.models import CampusLocation
    new = CampusLocation.query.filter_by(name="New Block").one()
    r = client.post("/admin/locations", data={"name": "Canteen", "zone": "Student Life"})
    assert b"already exists" in r.data
    client.post(f"/admin/locations?edit={new.id}", data={"name": "New Block 2", "zone": "Academic"})
    assert CampusLocation.query.get(new.id).name == "New Block 2"
    client.post(f"/admin/locations/{new.id}/toggle")
    assert not CampusLocation.query.get(new.id).is_active

    settings = {"w_text": 50, "w_image": 20, "w_colour": 10, "w_category": 10, "w_location": 5, "w_time": 5, "w_ocr": 20,
                "high_threshold": 85, "possible_threshold": 65, "store_threshold": 45, "duplicate_threshold": 90,
                "time_window_days": 20}
    client.post("/admin/settings", data=settings)
    from findit.services.settings import get_settings
    s = get_settings()
    assert s["weights"]["text"] == 0.5 and s["high_threshold"] == 85
    bad = dict(settings, possible_threshold=90)
    assert b"store" in client.post("/admin/settings", data=bad).data
    zero = {k: (0 if k.startswith("w_") else v) for k, v in settings.items()}
    assert b"greater than zero" in client.post("/admin/settings", data=zero).data
    assert b"Component weights" in client.get("/admin/settings").data
