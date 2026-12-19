"""Reading text on items (OCR) - acceptance criteria OCR-1 ... OCR-9.

EasyOCR itself is replaced by a FakeReader so the tests are fast and offline;
test_real_easyocr_reads_an_id_card runs the real model when it is installed.
"""
import sys
from datetime import datetime, timedelta

import pytest

from tests.conftest import found_form, login, logout, lost_form, make_user, photo_file
from findit.ai import ocr
from findit.ai.matching_engine import ItemFeatures, MatchConfig, MatchingEngine
from findit.ai import image_processing, text_processing
from findit.demo_data import draw_item
from findit.extensions import db
from findit.models import CampusLocation, FoundItem, Match, User
from findit.seed import ensure_database

CARD_TEXT = "ABC INSTITUTE OF TECHNOLOGY STUDENT IDENTITY CARD Name: RAHUL SHARMA Roll No: 23C5045 Dept: CSE"


class FakeReader:
    """Behaves like ocr.TextReader but returns a fixed text."""
    def __init__(self, text=CARD_TEXT):
        self.text = text
        self.available = True
        self.backend_label = "Fake OCR"
        self.load_error = None
        self.calls = 0

    def read(self, path):
        return self.read_detailed(path)[0]

    def read_detailed(self, path):
        self.calls += 1
        # one text box across the middle of the photo
        return self.text, ([(0.1, 0.4, 0.9, 0.6)] if self.text else [])


@pytest.fixture
def fake_reader(app):
    reader = FakeReader()
    ocr.set_text_reader(reader)
    yield reader
    ocr.set_text_reader(ocr.TextReader(enabled=False))


# --- OCR-5: word handling ---------------------------------------------------
def test_same_token_tolerates_ocr_mistakes_but_not_other_roll_numbers():
    assert ocr.same_token("23cs045", "23c5045")       # S read as 5
    assert ocr.same_token("rahul", "rahui")           # one wrong letter in a name
    assert not ocr.same_token("23cs045", "23cs046")   # classmate's roll number
    assert not ocr.same_token("ravi", "rani")         # short words must match exactly


def test_generic_card_words_and_colours_never_count():
    words = ocr.distinctive(ocr.tokens("STUDENT IDENTITY CARD ABC Institute of Technology 2025 Black"))
    assert words == {"abc"}


# --- OCR-3 / OCR-4: the score ------------------------------------------------
def test_text_on_item_similarity_rules():
    owner = "Lost my college ID card, blue lanyard. Rahul Sharma 23CS045"
    assert ocr.text_on_item_similarity(CARD_TEXT, owner, is_id_card=True) == 1.0
    other_card = "STUDENT IDENTITY CARD Name: PRIYA NAIR Roll No: 23CS112"
    assert ocr.text_on_item_similarity(other_card, owner, is_id_card=True) == 0.0
    # ordinary item: a brand the owner did not mention is not evidence against
    assert ocr.text_on_item_similarity("JBL TUNE", "black wireless earbuds", is_id_card=False) is None
    assert ocr.text_on_item_similarity("JBL TUNE", "black JBL earbuds", is_id_card=False) == 1.0
    # same surname only: weak evidence, not a match
    assert ocr.text_on_item_similarity("Name: AMIT SHARMA Roll No: 23CS200", owner, is_id_card=True) == 0.3333
    assert ocr.text_on_item_similarity("", owner, is_id_card=True) is None
    assert ocr.text_on_item_similarity("STUDENT IDENTITY CARD", owner, is_id_card=True) is None


def test_matching_usn_is_full_match_and_city_names_never_count():
    card = "BANGALORE INSTITUTE OF TECHNOLOGY Name: CHANDRADITYA A P USN: 1BI24CS037"
    assert ocr.text_on_item_similarity(card, "Aarav Sharma 1BI24CS037", is_id_card=True) == 1.0
    assert ocr.text_on_item_similarity(card, "Priya Nair Bangalore", is_id_card=True) == 0.0
    assert ocr.is_code("1bi24cs037") and not ocr.is_code("bit") and not ocr.is_code("2024")


def test_id_card_name_in_lost_description_counts_but_college_short_form_does_not():
    card = "BIT Name: CHANDRADITYA A P USN: 1BI24CS037"
    found = ItemFeatures(report_id=1, kind="found", text="ID card", category="id_card", ocr_text=card)
    named = ItemFeatures(report_id=1, kind="lost", text="ID card, name is chandraditya",
                         category="id_card", private_text="Aarav Sharma")
    college_only = ItemFeatures(report_id=2, kind="lost", text="Lost my BIT ID card",
                                category="id_card", private_text="Priya Nair")
    engine = _engine()
    assert engine.score_pair(named, found).components["ocr"] == 0.3333
    assert engine.score_pair(college_only, found).components["ocr"] == 0.0


def _engine():
    return MatchingEngine(MatchConfig(), text_encoder=text_processing.TextEncoder(enabled=False),
                          image_encoder=image_processing.ImageEncoder(enabled=False))


def _card(kind, report_id, text, **kw):
    now = datetime(2026, 3, 2, 10, 0)
    return ItemFeatures(report_id=report_id, kind=kind, text=text, category="id_card", colour="blue",
                        event_time=now if kind == "lost" else now + timedelta(hours=3), **kw)


def test_engine_ranks_the_right_owner_first_and_hides_the_words():
    engine = _engine()
    found = _card("found", 9, "Student ID card with blue lanyard. Category: ID Card", ocr_text=CARD_TEXT)
    rahul = _card("lost", 1, "College ID card with blue lanyard. Category: ID Card",
                  private_text="Rahul Sharma 23CS045")
    priya = _card("lost", 2, "College ID card with blue lanyard. Category: ID Card",
                  private_text="Priya Nair 23CS112")
    right, wrong = engine.score_pair(rahul, found), engine.score_pair(priya, found)
    assert right.components["ocr"] == 1.0 and wrong.components["ocr"] == 0.0
    assert right.score > wrong.score + 15
    reasons = " ".join(r["text"] for r in right.reasons + wrong.reasons).lower()
    assert "matches the owner's usn" in reasons and "someone else's card" in reasons
    assert right.score == 100 and wrong.score <= 30
    assert "rahul" not in reasons and "23c" not in reasons            # OCR-6: words never shown


def test_missing_text_leaves_component_out():
    engine = _engine()
    result = engine.score_pair(_card("lost", 1, "ID card"), _card("found", 2, "ID card"))
    assert result.components["ocr"] is None and "ocr" not in result.used_weights


# --- OCR-8: graceful fallback -----------------------------------------------
def test_reader_disabled_or_missing(monkeypatch):
    off = ocr.TextReader("none")
    assert not off.available and off.read("x.jpg") is None and "disabled" in off.load_error
    monkeypatch.setitem(sys.modules, "easyocr", None)      # "import easyocr" fails
    missing = ocr.TextReader("easyocr")
    assert not missing.available and "ModuleNotFoundError" in missing.load_error


# --- OCR-1 / OCR-2 / OCR-9: whole app ----------------------------------------
def test_id_card_flow_text_is_used_privately(client, fake_reader):
    owner = make_user("rahul@college.edu", name="Rahul Sharma")
    owner.student_id = "23CS045"
    db.session.commit()
    make_user("finder@college.edu", name="Finder")
    make_user("other@college.edu", name="Other")

    login(client, "rahul@college.edu")
    client.post("/lost/new", data=lost_form(item_name="College ID card", category="id_card", colour="blue",
                                            brand="", description="My college ID card on a blue lanyard",
                                            identifying_marks=""), follow_redirects=True)
    logout(client)

    login(client, "finder@college.edu")
    data = found_form(category="id_card", item_name="ID card", colour="blue", description="ID card on a lanyard",
                      photo=photo_file("id_card"))
    client.post("/found/new", data=data, content_type="multipart/form-data", follow_redirects=True)
    found = FoundItem.query.one()
    assert found.ocr_text == CARD_TEXT                       # OCR-1
    assert fake_reader.calls == 1                            # analysed once, reused when saving
    assert b"23C5045" in client.get(f"/found/{found.id}").data   # the finder sees what was read
    logout(client)

    match = Match.query.one()
    assert match.ocr_score == 1.0 and match.level == "high"

    login(client, "rahul@college.edu")                       # OCR-2: the owner never sees the text
    for url in (f"/matches/{match.id}", "/notifications", "/alerts/", "/dashboard"):
        page = client.get(url).data
        assert b"23C5045" not in page and b"ABC INSTITUTE" not in page, url
    assert b"Text on item" in client.get(f"/matches/{match.id}").data
    logout(client)

    login(client, "other@college.edu")
    assert client.get(f"/found/{found.id}").status_code in (403, 404)
    logout(client)

    login(client, "finder@college.edu")                      # OCR-9
    client.post(f"/found/{found.id}/delete-photo")
    assert db.session.get(FoundItem, found.id).ocr_text is None


def test_analyze_image_suggests_id_card_from_text(client, fake_reader):      # OCR-7
    make_user("finder@college.edu")
    login(client, "finder@college.edu")
    r = client.post("/api/analyze-image", data={"photo": photo_file("id_card")},
                    content_type="multipart/form-data")
    body = r.get_json()
    assert body["category"] == "id_card" and body["category_source"] == "text"
    assert body["ocr_text"] == CARD_TEXT
    fake_reader.text = "JBL TUNE 230NC"
    body = client.post("/api/analyze-image", data={"photo": photo_file("earbuds")},
                       content_type="multipart/form-data").get_json()
    assert body["category"] is None and body["ocr_text"] == "JBL TUNE 230NC"


def test_admin_sees_ocr_status_and_weight(client, fake_reader):
    make_user("admin@college.edu", role="admin", password="Admin12345")
    login(client, "admin@college.edu", password="Admin12345", admin=True)
    assert b"Text on photos (OCR): Fake OCR" in client.get("/admin/").data
    assert b"Text on item" in client.get("/admin/settings").data


def test_old_database_gets_new_columns(app):
    db.session.execute(db.text("ALTER TABLE matches DROP COLUMN ocr_score"))
    db.session.commit()
    ensure_database()
    columns = {c["name"] for c in db.inspect(db.engine).get_columns("matches")}
    assert "ocr_score" in columns
    assert User.query.count() == 0


def test_old_database_loses_map_coordinates(app):
    """Databases created before the X/Y coordinates were removed: the old
    NOT NULL columns are dropped, so new campus locations can still be saved."""
    db.session.execute(db.text("ALTER TABLE campus_locations ADD COLUMN map_x FLOAT NOT NULL DEFAULT 0"))
    db.session.execute(db.text("ALTER TABLE campus_locations ADD COLUMN map_y FLOAT NOT NULL DEFAULT 0"))
    db.session.commit()
    ensure_database()
    columns = {c["name"] for c in db.inspect(db.engine).get_columns("campus_locations")}
    assert "map_x" not in columns and "map_y" not in columns
    db.session.add(CampusLocation(name="New Block", zone="Academic"))
    db.session.commit()


# --- Real model (runs only when EasyOCR and its models are available) --------
def test_real_easyocr_reads_an_id_card(tmp_path):
    pytest.importorskip("easyocr")
    reader = ocr.TextReader("easyocr")
    if not reader.available:
        pytest.skip(f"EasyOCR not available offline: {reader.load_error}")
    path = tmp_path / "card.png"
    draw_item("id_card", 0, 1).save(path)
    text = reader.read(path)
    assert text is not None
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (640, 260), (240, 244, 250))
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 26)
    except OSError:
        font = ImageFont.load_default(size=26)
    d = ImageDraw.Draw(img)
    d.text((20, 40), "STUDENT IDENTITY CARD", fill="black", font=font)
    d.text((20, 110), "Name: RAHUL SHARMA", fill="black", font=font)
    d.text((20, 180), "Roll No: 23CS045", fill="black", font=font)
    img.save(path)
    text = reader.read(path)
    assert ocr.text_on_item_similarity(text, "Rahul Sharma 23CS045", is_id_card=True) == 1.0


# --- ID card rule: USN 100 %, name 85 %, college/city only 55 %, other USN low --
CARD = "BANGALORE INSTITUTE OF TECHNOLOGY BIT Name: CHANDRADITYA A P USN: 1BI24CS037"


def _id_lost(text, private):
    return ItemFeatures(report_id=1, kind="lost", text=text, category="id_card", private_text=private)


def test_id_card_evidence_levels():
    assert ocr.id_card_evidence(CARD, "Aarav Sharma 1BI24CS037", "ID card") == "usn"
    assert ocr.id_card_evidence(CARD, "Aarav Sharma", "id card, USN 1B124C5037") == "usn"   # OCR look-alikes
    assert ocr.id_card_evidence(CARD, "Priya Nair 1BI24CS112", "ID card chandraditya") == "conflict"
    assert ocr.id_card_evidence(CARD, "Chandraditya A P", "my ID card") == "name"
    assert ocr.id_card_evidence(CARD, "Aarav Sharma", "name is mentioned a s chandraditya") == "name"
    assert ocr.id_card_evidence(CARD, "Priya Nair", "Lost my BIT ID card") == "address"
    assert ocr.id_card_evidence(CARD, "Priya Nair", "Lost my ID card in Bangalore") == "address"
    assert ocr.id_card_evidence(CARD, "Priya Nair", "Lost my ID card") is None
    assert ocr.id_card_evidence("STUDENT IDENTITY CARD", "Priya Nair", "ID card") is None


def test_id_card_scores_follow_the_rule():
    found = ItemFeatures(report_id=1, kind="found", text="ID card", category="id_card", ocr_text=CARD)
    engine = _engine()
    usn = engine.score_pair(_id_lost("ID card", "Aarav Sharma 1BI24CS037"), found)
    assert usn.score == 100 and usn.level == "high" and usn.id_evidence == "usn"
    assert "USN" in usn.reasons[0]["text"] and "1BI24CS037" not in usn.reasons[0]["text"]
    assert engine.score_pair(_id_lost("ID card", "Chandraditya A P"), found).score >= 85
    assert engine.score_pair(_id_lost("Lost my BIT ID card", "Priya Nair"), found).score == 55
    other = engine.score_pair(_id_lost("ID card", "Priya Nair 1BI24CS112"), found)
    assert other.score <= 30 and other.level == "low" and other.reasons[0]["positive"] is False
    # Non-ID items are untouched by the rule.
    bottle = ItemFeatures(report_id=2, kind="found", text="bottle", category="water_bottle", ocr_text=CARD)
    lost_bottle = ItemFeatures(report_id=2, kind="lost", text="bottle", category="water_bottle",
                               private_text="Aarav Sharma 1BI24CS037")
    assert engine.score_pair(lost_bottle, bottle).id_evidence is None
