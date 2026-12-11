"""Lost/found reporting, uploads, privacy (LOST-*, FOUND-*, SEC-*; spec tests 2, 3)."""
import io

from findit.models import CommunityAlert, FoundItem, LostItem, Match, Status
from tests.conftest import found_form, login, logout, lost_form, make_user, photo_file


def test_report_lost_without_photo_stays_active(client):
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    r = client.post("/lost/new", data=lost_form(), follow_redirects=True)
    assert r.status_code == 200
    assert b"kept ACTIVE" in r.data
    lost = LostItem.query.one()
    assert lost.status == Status.ACTIVE                      # LOST-4: not closed without a match
    assert "earbuds" in lost.search_text.lower() and "Initials AS" in lost.search_text   # LOST-3
    assert lost.image_filename is None                       # LOST-2


def test_report_lost_with_photo_detects_colour(client):
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    client.post("/lost/new", data=lost_form(colour="", photo=photo_file("bottle")),
                content_type="multipart/form-data", follow_redirects=True)
    lost = LostItem.query.one()
    assert lost.image_filename.endswith(".jpg") and lost.colour == "blue"
    assert lost.image_embedding is not None and lost.image_embedding_model == "handcrafted:v1"


def test_lost_form_validation(client):
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    r = client.post("/lost/new", data=lost_form(description="short", location_id="0"))
    assert r.status_code in (200, 400)
    assert LostItem.query.count() == 0
    r = client.post("/lost/new", data=lost_form(lost_at="2999-01-01T10:00"))
    assert b"cannot be in the future" in r.data


def test_report_found_with_photo_only_minimum_fields(client):
    make_user("finder@college.edu")
    login(client, "finder@college.edu")
    data = found_form(category="", item_name="", colour="", description="", photo=photo_file("earbuds"))
    r = client.post("/found/new", data=data, content_type="multipart/form-data", follow_redirects=True)
    assert b"Thank you" in r.data
    found = FoundItem.query.one()
    # No pretrained model in tests -> category falls back to "other", colour still detected
    assert found.category == "other" and found.colour == "black"
    assert found.description.startswith("Black item, found near Juice Corner")
    assert found.ai_description


def test_report_found_without_photo_needs_category(client):
    make_user("finder@college.edu")
    login(client, "finder@college.edu")
    r = client.post("/found/new", data=found_form(category=""))
    assert b"upload a photo so FindIT can suggest one" in r.data
    r = client.post("/found/new", data=found_form(description="", item_name=""))
    assert b"short description or item name" in r.data
    assert FoundItem.query.count() == 0


def test_analyze_image_endpoint(client):
    make_user("finder@college.edu")
    login(client, "finder@college.edu")
    r = client.post("/api/analyze-image", data={"photo": photo_file("bottle")}, content_type="multipart/form-data")
    body = r.get_json()
    assert r.status_code == 200 and body["colour"] == "blue"
    assert body["category_available"] is False and "fallback" in body["model"].lower()
    assert body["description"] == "Blue item."
    bad = client.post("/api/analyze-image", data={"photo": (io.BytesIO(b"not an image"), "x.jpg")},
                      content_type="multipart/form-data")
    assert bad.status_code == 400


def test_upload_validation(client):
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    r = client.post("/lost/new", data=lost_form(photo=(io.BytesIO(b"hello"), "notes.txt")),
                    content_type="multipart/form-data")
    assert b"Images only" in r.data
    r = client.post("/lost/new", data=lost_form(photo=(io.BytesIO(b"<?php evil ?>"), "evil.jpg")),
                    content_type="multipart/form-data")
    assert b"not a valid image" in r.data
    assert LostItem.query.count() == 0


def test_upload_too_large(app, client):
    app.config["MAX_UPLOAD_MB"] = 0
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    r = client.post("/lost/new", data=lost_form(photo=photo_file()), content_type="multipart/form-data")
    assert b"too large" in r.data


def test_users_cannot_access_other_users_reports_or_photos(client):
    make_user("owner@college.edu")
    make_user("other@college.edu")
    login(client, "owner@college.edu")
    client.post("/lost/new", data=lost_form(photo=photo_file()), content_type="multipart/form-data")
    lost = LostItem.query.one()
    assert client.get(f"/uploads/{lost.image_filename}").status_code == 200
    logout(client)
    login(client, "other@college.edu")
    assert client.get(f"/lost/{lost.id}").status_code == 403
    assert client.post(f"/lost/{lost.id}/recovered").status_code == 403
    assert client.post(f"/lost/{lost.id}/close").status_code == 403
    assert client.get(f"/uploads/{lost.image_filename}").status_code == 404     # SEC-2
    assert LostItem.query.one().status == Status.ACTIVE


def test_withdraw_and_rematch_and_delete_photo(client):
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    client.post("/lost/new", data=lost_form(photo=photo_file()), content_type="multipart/form-data")
    lost = LostItem.query.one()
    r = client.post(f"/lost/{lost.id}/rematch", follow_redirects=True)
    assert b"Matching re-run" in r.data
    client.post(f"/lost/{lost.id}/delete-photo")
    assert LostItem.query.one().image_filename is None
    client.post(f"/lost/{lost.id}/close")
    lost = LostItem.query.one()
    assert lost.status == Status.CLOSED and lost.alert.is_active is False


def test_my_reports_and_dashboard(client):
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    client.post("/lost/new", data=lost_form())
    client.post("/found/new", data=found_form(item_name="Umbrella", category="umbrella",
                                              description="Black umbrella"))
    assert b"Wireless earbuds" in client.get("/my-reports").data
    assert b"Umbrella" in client.get("/my-reports?tab=found").data
    assert b"Wireless earbuds" not in client.get("/my-reports?status=closed").data
    r = client.get("/dashboard")
    assert b"Lost items reported" in r.data and b"Community alerts" in r.data
    found = FoundItem.query.one()
    assert client.get(f"/found/{found.id}").status_code == 200
    client.post(f"/found/{found.id}/returned")
    assert FoundItem.query.one().status == Status.RECOVERED


def test_own_lost_and_found_never_matched(client):
    make_user("same@college.edu")
    login(client, "same@college.edu")
    client.post("/lost/new", data=lost_form())
    client.post("/found/new", data=found_form())
    assert Match.query.count() == 0                       # MATCH-10


def test_landing_page(client):
    r = client.get("/")
    assert r.status_code == 200 and b"Let FindIT find it" in r.data


def test_404_page(client):
    assert b"Page not found" in client.get("/no-such-page").data


def test_community_alert_created_for_lost_report(client):
    make_user("owner@college.edu")
    login(client, "owner@college.edu")
    client.post("/lost/new", data=lost_form(description="Black earbuds. Call me on 98765 43210 or a@b.com"))
    alert = CommunityAlert.query.one()
    assert alert.is_active and "Canteen" in alert.message
    assert "98765" not in alert.message and "a@b.com" not in alert.message      # ALERT-1
    assert "Initials AS" not in alert.message                                  # private details hidden
    client.post("/lost/new", data=lost_form(item_name="Pen drive", post_alert=""))
    assert CommunityAlert.query.count() == 1                                   # opt-out respected
