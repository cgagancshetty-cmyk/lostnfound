"""Proof of ownership (hidden details), smart search and blurred text.

The hidden details CLIP would detect are written straight into the database
here, so the tests run offline. The detection maths is tested with a fake
CLIP text encoder.
"""
import json

import numpy as np
from PIL import Image

from findit.ai import ocr, visual_details
from findit.ai.visual_details import check_claim, detect, groups_for, prompts_for
from findit.models import ActivityLog, FoundItem, LostItem, Match, MatchStatus, Notification, OwnershipCheck
from findit.services import verification
from tests.conftest import found_form, login, logout, lost_form, make_user, photo_file

SPIDER = [{"group": "character", "label": "Spider-Man", "confidence": 0.9}]


# ---------------------------------------------------------------------------
# Detection (fake CLIP: every sentence gets its own direction)
# ---------------------------------------------------------------------------
class FakeTextSpace:
    def __init__(self, category):
        self.sentences = []
        for group in groups_for(category):
            options, nones = prompts_for(group, category)
            self.sentences += options + nones

    def encode(self, texts):
        out = np.zeros((len(texts), len(self.sentences)), dtype=np.float32)
        for row, text in enumerate(texts):
            out[row, self.sentences.index(text)] = 1.0
        return out

    def image_like(self, sentence, strength=0.2):
        v = np.full(len(self.sentences), 0.01, dtype=np.float32)
        v[self.sentences.index(sentence)] = strength
        return v / np.linalg.norm(v)


def test_detect_keeps_only_confident_details():
    space = FakeTextSpace("keys")
    photo = space.image_like("a photo of keys with a Spider-Man keychain")
    found = detect(photo, "keys", space.encode)
    assert found[0]["group"] == "character" and found[0]["label"] == "Spider-Man"
    assert found[0]["confidence"] >= visual_details.KEYS_THRESHOLD
    # a photo that looks like plain keys: nothing is kept
    assert detect(space.image_like("a photo of keys"), "keys", space.encode) == []
    assert detect(None, "keys", space.encode) == []
    assert groups_for("other") == []


# ---------------------------------------------------------------------------
# Checking a claimant's description
# ---------------------------------------------------------------------------
def test_correct_detail_verifies_in_any_spelling():
    for text in ("my keys have a spiderman keychain", "Spider-Man key ring", "it has a spider man figure"):
        result = check_claim(text, "keys", SPIDER)
        assert result.status == "verified", text
        assert "Spider-Man" in result.matched[0]


def test_wrong_detail_or_guessing_is_rejected():
    assert check_claim("black keys with a batman keychain", "keys", SPIDER).status == "not_verified"
    guess = check_claim("keychain is spiderman or batman or groot", "keys", SPIDER)
    assert guess.status == "not_verified" and "character" in guess.contradicted
    assert check_claim("just black keys", "keys", SPIDER).status == "not_verified"
    # one guess per kind of detail: a group answered wrongly before cannot verify later
    assert check_claim("spiderman keychain", "keys", SPIDER, burned_groups=["character"]).status == "not_verified"


def test_nothing_secret_cannot_be_checked():
    assert check_claim("black keys", "keys", []).status == "cannot_check"
    # a tag colour alone is too easy to guess
    tag = [{"group": "tag", "label": "orange", "confidence": 0.8}]
    assert check_claim("orange tag", "keys", tag).status == "cannot_check"
    both = check_claim("spiderman keychain and an orange tag", "keys", SPIDER + tag)
    assert both.status == "verified" and "tag / lanyard colour" in both.matched
    assert check_claim("spiderman keychain, the tag is red", "keys", SPIDER + tag).status == "verified"
    assert check_claim("black keys", "keys", tag).contradicted == []     # a key colour is not a tag colour


def test_text_on_item_and_finder_note():
    card = "STUDENT IDENTITY CARD Name: PRIYA NAIR Roll No: 23CS112"
    assert check_claim("my ID card, Priya Nair 23CS112", "id_card", [], ocr_text=card).status == "verified"
    # ID cards need two matching words (e.g. name + roll number), not just a first name
    assert check_claim("my card, name Priya", "id_card", [], ocr_text=card).status == "not_verified"
    assert check_claim("bottle with RAHUL written on it", "water_bottle", [], ocr_text="RAHUL").status == "verified"
    note = "Small dent near the cap and a Manchester United sticker"
    assert check_claim("it has a manchester united sticker", "water_bottle", [], finder_note=note).status == "verified"
    # common words such as "dent" or "sticker" prove nothing
    assert check_claim("it has a dent and a sticker", "water_bottle", [], finder_note=note).status == "not_verified"


def test_details_in_public_alerts_are_no_secret():
    public = "Black keys with a Spider-Man keychain reported missing near the Canteen."
    assert check_claim("spiderman keychain", "keys", SPIDER, public_text=public).status == "not_verified"


# ---------------------------------------------------------------------------
# Blur
# ---------------------------------------------------------------------------
def test_blur_changes_only_the_text_area():
    img = Image.new("RGB", (200, 100), "white")
    for x in range(40, 160, 6):           # black "text" stripes in the middle
        img.paste((0, 0, 0), (x, 40, x + 3, 60))
    out = ocr.blur_regions(img, [(0.2, 0.4, 0.8, 0.6)])
    before = np.asarray(img, dtype=np.float32)
    after = np.asarray(out, dtype=np.float32)
    assert after[40:60, 40:160].std() < before[40:60, 40:160].std() / 2     # stripes smeared
    assert np.array_equal(after[:30], before[:30])                         # rest untouched


# ---------------------------------------------------------------------------
# Web workflow
# ---------------------------------------------------------------------------
def _keys_lost_then_found(client, marks="", details=SPIDER, ocr_text=""):
    make_user("owner@college.edu", name="Olivia Owner")
    make_user("finder@college.edu", name="Fred Finder")
    login(client, "owner@college.edu")
    client.post("/lost/new", data=lost_form(item_name="Bike keys", category="keys", brand="",
                                            description="Two silver keys on a ring", colour="silver",
                                            identifying_marks=marks), content_type="multipart/form-data")
    logout(client)
    login(client, "finder@college.edu")
    client.post("/found/new", data=found_form(category="keys", item_name="Keys with figure", colour="silver",
                                              description="Two silver keys on a ring",
                                              photo=photo_file("keys")), content_type="multipart/form-data")
    found = FoundItem.query.one()
    found.visual_details_json = json.dumps(details)
    found.ocr_text = ocr_text
    from findit.extensions import db
    db.session.commit()
    logout(client)
    return found


def test_owner_cannot_see_photo_until_details_are_described(client):
    found = _keys_lost_then_found(client)
    match = Match.query.one()
    login(client, "owner@college.edu")
    page = client.get(f"/matches/{match.id}").data
    assert b"Keys with figure" not in page and b"Found Keys" in page and b"Prove it" in page
    assert client.get(f"/uploads/{found.image_filename}").status_code == 404

    r = client.post(f"/matches/{match.id}/claim", data={"proof": "There is a batman keychain"}, follow_redirects=True)
    assert b"2 attempts left" in r.data
    assert Match.query.one().status == MatchStatus.SUGGESTED                   # not sent yet
    assert ActivityLog.query.filter_by(action="ownership_check_failed").count() == 1

    # the character group is used up: naming the right one now does not help
    client.post(f"/matches/{match.id}/claim", data={"proof": "Sorry, it is a Spider-Man keychain"})
    assert client.get(f"/uploads/{found.image_filename}").status_code == 404
    client.post(f"/matches/{match.id}/claim", data={"proof": "Silver keys, nothing else"})
    match = Match.query.one()
    assert match.status == MatchStatus.CLAIM_REQUESTED and match.claim_check == "not_verified"
    logout(client)
    login(client, "finder@college.edu")
    assert b"Not verified" in client.get(f"/matches/{match.id}").data


def test_correct_description_unlocks_photo_and_tells_finder(client):
    found = _keys_lost_then_found(client)
    match = Match.query.one()
    login(client, "owner@college.edu")
    r = client.post(f"/matches/{match.id}/claim", data={"proof": "My keys have a spiderman keychain"},
                    follow_redirects=True)
    assert b"Details verified" in r.data and b"Keys with figure" in r.data
    assert client.get(f"/uploads/{found.image_filename}").status_code == 200
    match = Match.query.one()
    assert match.claim_check == "verified" and match.status == MatchStatus.CLAIM_REQUESTED
    assert Notification.query.filter_by(user_id=found.user_id, kind="claim").count() == 1
    logout(client)
    login(client, "finder@college.edu")
    assert b"Details verified" in client.get(f"/matches/{match.id}").data


def test_lost_report_details_verify_automatically(client):
    found = _keys_lost_then_found(client, marks="Spider-Man keychain attached")
    match = Match.query.one()
    login(client, "owner@college.edu")
    page = client.get(f"/matches/{match.id}").data
    assert b"photo is unlocked" in page and b"Keys with figure" in page
    check = OwnershipCheck.query.one()
    assert check.verified and check.method == "lost_report" and check.attempts == 0
    assert client.get(f"/uploads/{found.image_filename}").status_code == 200


class BoxReader:
    """Fake OCR: the same text, in a box across the middle of every photo."""
    available, backend_label, load_error = True, "Fake OCR", None

    def read(self, path):
        return self.read_detailed(path)[0]

    def read_detailed(self, path):
        return "OLIVIA 23CS001", [(0.1, 0.3, 0.9, 0.7)]


def test_text_on_photo_is_blurred_for_owner(client, app):
    previous = ocr.get_text_reader()
    ocr.set_text_reader(BoxReader())
    try:
        found = _keys_lost_then_found(client, details=[], ocr_text="OLIVIA 23CS001")
    finally:
        ocr.set_text_reader(previous)
    assert found.blurred_filename and found.blurred_filename.endswith("_blur.jpg")   # made when reported
    match = Match.query.one()
    login(client, "owner@college.edu")
    client.post(f"/matches/{match.id}/claim", data={"proof": "keys with OLIVIA 23CS001 on the tag"})
    assert Match.query.one().claim_check == "verified"
    folder = app.config["UPLOAD_FOLDER"]
    served = client.get(f"/uploads/{found.image_filename}").data
    assert served == open(f"{folder}/{found.blurred_filename}", "rb").read()        # owner: blurred copy
    assert client.get(f"/uploads/{found.blurred_filename}").status_code == 404     # no direct access
    logout(client)
    login(client, "finder@college.edu")
    original = open(f"{folder}/{found.image_filename}", "rb").read()
    assert client.get(f"/uploads/{found.image_filename}").data == original         # finder: original
    client.post(f"/found/{found.id}/delete-photo")
    assert FoundItem.query.one().blurred_filename is None


def test_smart_search_hides_details_and_needs_proof(client):
    found = _keys_lost_then_found(client)
    make_user("stranger@college.edu")
    login(client, "stranger@college.edu")
    page = client.get("/matches/search?q=my car key").data
    assert b"Found Keys" in page and b"Keys with figure" not in page and found.image_filename.encode() not in page
    assert b"No open found items" in client.get("/matches/search?q=umbrella").data

    r = client.post(f"/matches/search/found/{found.id}", data={"proof": "black keys with a red tag"},
                    follow_redirects=True)
    assert b"does not match" in r.data and LostItem.query.filter_by(user_id=3).count() == 0
    r = client.post(f"/matches/search/found/{found.id}", data={"proof": "keys with a Spider-Man keychain"},
                    follow_redirects=True)
    assert b"Details verified" in r.data
    lost = LostItem.query.filter_by(user_id=3).one()          # a lost report is created for the claim
    match = Match.query.filter_by(lost_item_id=lost.id).one()
    assert match.status == MatchStatus.CLAIM_REQUESTED and match.claim_check == "verified"
    assert client.get(f"/matches/search/found/{found.id}").status_code == 302      # already claimed
    # the finder cannot claim their own item
    logout(client)
    login(client, "finder@college.edu")
    assert client.get(f"/matches/search/found/{found.id}").status_code == 404


def test_item_without_secrets_goes_to_finder(client):
    found = _keys_lost_then_found(client, details=[])
    make_user("stranger@college.edu")
    login(client, "stranger@college.edu")
    r = client.post(f"/matches/search/found/{found.id}", data={"proof": "plain silver keys"}, follow_redirects=True)
    assert b"finder will compare" in r.data
    match = Match.query.filter(Match.lost_item.has(user_id=3)).one()
    assert match.claim_check == "cannot_check"
    assert client.get(f"/uploads/{found.image_filename}").status_code == 404      # still hidden


def test_daily_limit_and_search_categories(client, app):
    found = _keys_lost_then_found(client)
    stranger = make_user("stranger@college.edu")
    for _ in range(verification.DAILY_FAILURE_LIMIT):
        verification.log_activity("ownership_check_failed", "test", stranger.id)
    from findit.extensions import db
    db.session.commit()
    login(client, "stranger@college.edu")
    r = client.post(f"/matches/search/found/{found.id}", data={"proof": "spiderman keychain"}, follow_redirects=True)
    assert b"try again tomorrow" in r.data and OwnershipCheck.query.filter_by(user_id=stranger.id).count() == 0
    assert verification.search_categories("airpods")[0] == "earphones"
    assert verification.search_categories("") == []


def test_finder_corrects_hidden_details(client):
    found = _keys_lost_then_found(client)
    make_user("stranger@college.edu")
    login(client, "stranger@college.edu")
    assert client.post(f"/found/{found.id}/details", data={"remove": "Spider-Man"}).status_code == 403
    logout(client)
    login(client, "finder@college.edu")
    page = client.get(f"/found/{found.id}").data
    assert b"Hidden details" in page and b"Spider-Man" in page
    client.post(f"/found/{found.id}/details", data={"remove": "Spider-Man"})
    client.post(f"/found/{found.id}/details", data={"finder_note": "Manchester United bottle opener on the ring"})
    found = FoundItem.query.one()
    assert found.visual_details == [] and "Manchester" in found.finder_note
    assert "manchester" in found.search_text.lower()       # the note also helps matching
    assert check_claim("a manchester united opener", "keys", [], finder_note=found.finder_note).status == "verified"
