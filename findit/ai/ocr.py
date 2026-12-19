"""Reading text on items (OCR) and using it as matching evidence.

Backend
    EasyOCR (https://github.com/JaidedAI/EasyOCR), a pretrained text detector
    + recogniser that runs locally on PyTorch (~95 MB of models, CPU). It
    reads printed text well (ID cards, brand names) and neat handwriting
    reasonably.

How the text is used
    The words read from a *found* item's photo are compared with what we know
    about the owner of a lost item: the lost report, the text on the owner's
    own photo, and the owner's account name and student ID. Matching words
    (e.g. the name and roll number on an ID card) are strong evidence.

Privacy
    The text read from a photo is evidence for the matching engine only. It is
    shown to the student who uploaded the photo and to admins, never to the
    other student (match reasons only say "matches" / "does not match").

If EasyOCR is not installed or its model cannot be loaded, ``TextReader``
reports ``available = False`` and the "Text on item" component is simply left
out of every score.
"""
import logging
import os
import re
import threading
from difflib import SequenceMatcher

import numpy as np
from PIL import ImageFilter

from . import image_processing

log = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 500      # characters stored per photo
MAX_SIDE = 1280            # photos are shrunk to this before reading (speed)
MIN_CONFIDENCE = 0.3       # EasyOCR boxes below this confidence are ignored
FUZZY_RATIO = 0.8          # how similar two names must be ("rahui" ~ "rahul")
FULL_MATCH_WORDS = 3       # e.g. first name + surname + roll number

# Words that are printed on every ID card (or are too common to identify
# anyone) - they never count as a match.
GENERIC_WORDS = {
    # card wording
    "student", "students", "identity", "card", "college", "university", "institute", "institution",
    "school", "academy", "technology", "technological", "engineering", "science", "sciences", "arts",
    "commerce", "management", "polytechnic", "campus", "name", "roll", "reg", "regd", "registration",
    "register", "enrolment", "enrollment", "usn", "dept", "department", "branch", "course", "year",
    "semester", "sem", "batch", "valid", "validity", "upto", "till", "issue", "issued", "date", "dob",
    "birth", "blood", "group", "address", "phone", "mobile", "contact", "emergency", "signature",
    "principal", "director", "dean", "registrar", "authority", "holder", "father", "mother", "guardian",
    "government", "india", "indian", "national", "state", "city", "road", "street", "nagar", "district",
    "library", "hostel", "member", "membership", "number", "code", "the", "and", "for", "with", "from",
    "this", "that", "property", "please", "return", "found", "lost", "made", "china", "www", "com",
    # departments and degrees (shared by hundreds of students)
    "cse", "ece", "eee", "mech", "mechanical", "civil", "ise", "aiml", "aids", "csbs", "chem", "biotech",
    "btech", "mtech", "bca", "mca", "bsc", "msc", "bcom", "mba", "bba", "phd", "first", "second", "third",
    "fourth", "2nd", "3rd", "4th",
    # colours
    "black", "white", "grey", "gray", "silver", "blue", "navy", "red", "maroon", "pink", "purple",
    "green", "yellow", "orange", "brown", "beige", "gold", "golden",
    # item words
    "bottle", "water", "wallet", "purse", "bag", "keys", "key", "book", "notebook", "books",
    "calculator", "scientific", "watch", "phone", "earphones", "earbuds", "headphones", "wireless",
    "bluetooth", "charging", "case", "umbrella", "spectacles", "glasses", "pen", "pencil",
}
# Cities printed in the college address on every card of a college: they say
# where a card is from, never whose it is.
CITY_WORDS = {
    "bangalore", "bengaluru", "mysore", "mysuru", "mangalore", "mangaluru", "hubli", "dharwad",
    "belgaum", "belagavi", "tumkur", "tumakuru", "davangere", "shimoga", "shivamogga", "udupi",
    "manipal", "mumbai", "delhi", "chennai", "hyderabad", "pune", "kolkata", "karnataka",
}
GENERIC_WORDS |= CITY_WORDS
ID_CARD_WORDS = {"identity", "student", "card", "roll", "reg", "registration", "usn", "enrolment",
                 "enrollment", "college", "university", "institute", "valid"}

# Characters OCR often confuses inside codes such as roll numbers.
_LOOK_ALIKES = str.maketrans({"o": "0", "i": "1", "l": "1", "s": "5", "b": "8", "z": "2"})
_SPLIT = re.compile(r"[^a-z0-9]+")


# ---------------------------------------------------------------------------
# Word handling
# ---------------------------------------------------------------------------
def tokens(text):
    """Lower-case words of 3+ letters/digits."""
    return {t for t in _SPLIT.split((text or "").lower()) if len(t) >= 3}


def distinctive(words):
    """Words that could identify an item or its owner."""
    return {w for w in words
            if w not in GENERIC_WORDS and not (w.isdigit() and len(w) < 5)}


def same_token(a, b):
    """True if two words should be treated as the same, allowing for small
    OCR mistakes. Codes (anything with a digit) must match exactly after
    correcting look-alike characters, so 23CS045 == 23C5045 but != 23CS046."""
    if any(c.isdigit() for c in a + b):
        return a.translate(_LOOK_ALIKES) == b.translate(_LOOK_ALIKES)
    if a == b:
        return True
    if len(a) >= 5 and len(b) >= 5:
        return SequenceMatcher(None, a, b).ratio() >= FUZZY_RATIO
    return False


def text_on_item_similarity(found_text, owner_side_text, is_id_card=False):
    """Score 0..1 for "does the text on the found item fit the owner?".

    Ordinary items: any matching word (a brand, a name written inside) = 1.0;
        no matching word = None (left out), because a brand the owner did not
        mention is not evidence against.
    ID cards: every printed detail should belong to the owner, so the score is
        the share of matching words (3 = name + surname + roll number is full),
        and a readable card (2+ words) with no match at all scores 0.
    Returns None when nothing useful was read.
    """
    found_words = distinctive(tokens(found_text))
    if not found_words:
        return None
    owner_words = tokens(owner_side_text)
    matched = sum(1 for f in found_words if any(same_token(f, o) for o in owner_words))
    if not is_id_card:
        return 1.0 if matched else None
    if matched == 0:
        return 0.0 if len(found_words) >= 2 else None
    # A roll number / USN (letters and digits, 6+ characters) belongs to one
    # student only, so finding it on the card is a full match by itself.
    if any(is_code(f) and any(same_token(f, o) for o in owner_words) for f in found_words):
        return 1.0
    return round(min(1.0, matched / min(FULL_MATCH_WORDS, len(found_words))), 4)


def is_code(word):
    """A roll number or USN such as 1BI24CS037: 6+ characters, letters and digits."""
    return len(word) >= 6 and any(c.isdigit() for c in word) and any(c.isalpha() for c in word)


def _any_same(words_a, words_b):
    return any(same_token(a, b) for a in words_a for b in words_b)


def id_card_evidence(found_text, owner_details, lost_report_text):
    """What the text on a found ID card says about a lost report's owner.

    owner_details    the owner's account name, student ID and private details
    lost_report_text everything written in the lost report

    Returns, strongest first:
      "usn"      a USN / roll number on the card matches the owner's
      "conflict" the card has a USN, the owner gave one, and they differ:
                 it is someone else's card (checked before the name, so two
                 students with the same name are not confused)
      "name"     the name on the card matches the owner's name
      "address"  only the college short form or city matches (e.g. "BIT")
      None       nothing useful read, or nothing matches
    """
    card = tokens(found_text)
    owner_all = tokens(owner_details) | tokens(lost_report_text)
    card_codes = {w for w in card if is_code(w)}
    owner_codes = {w for w in owner_all if is_code(w)}
    if _any_same(card_codes, owner_codes):
        return "usn"
    if card_codes and owner_codes:
        return "conflict"
    # Name: any word of the owner's account name / private details, or a long
    # word (5+ letters) from the lost report such as "name is chandraditya".
    owner_names = {w for w in distinctive(tokens(owner_details)) if not is_code(w)}
    owner_names |= {w for w in distinctive(tokens(lost_report_text)) if len(w) >= 5 and not is_code(w)}
    card_names = {w for w in distinctive(card) if not is_code(w)}
    if _any_same(card_names, owner_names):
        return "name"
    # Address: a city, or a short college name such as "BIT" or "RVCE".
    card_places = {w for w in card if w in CITY_WORDS
                   or (w.isalpha() and len(w) <= 4 and w not in GENERIC_WORDS)}
    if _any_same(card_places, tokens(lost_report_text)):
        return "address"
    return None


def looks_like_id_card(text):
    """At least two typical ID-card words, e.g. "STUDENT IDENTITY CARD"."""
    return len(tokens(text) & ID_CARD_WORDS) >= 2


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------
class TextReader:
    def __init__(self, engine="easyocr", enabled=True, languages=("en",)):
        self.engine = (engine or "").lower()
        self.enabled = enabled and self.engine not in ("", "none", "off", "false", "0")
        self.languages = list(languages)
        self._reader = None
        self._load_attempted = False
        self._lock = threading.Lock()
        self.load_error = None

    def _load(self):
        with self._lock:
            if self._load_attempted:
                return
            self._load_attempted = True
            if not self.enabled:
                self.load_error = "Text reading (OCR) disabled by configuration."
                return
            try:
                import easyocr
                log.info("Loading EasyOCR ...")
                self._reader = easyocr.Reader(self.languages, gpu=False, verbose=False)
                log.info("EasyOCR loaded.")
            except Exception as exc:   # not installed, no internet for the first download, ...
                self.load_error = f"{type(exc).__name__}: {exc}"
                log.warning("Could not load EasyOCR (%s). Text on photos will not be read.", self.load_error)
                self._reader = None

    @property
    def available(self):
        self._load()
        return self._reader is not None

    @property
    def backend_label(self):
        return "EasyOCR (English)" if self.available else "Not available"

    def read(self, path_or_img):
        """Text found on the photo (max 500 chars), "" if none, or None if the
        reader is unavailable or failed (so it can be retried later)."""
        result = self.read_detailed(path_or_img)
        return None if result is None else result[0]

    def read_detailed(self, path_or_img):
        """(text, boxes) where boxes are the text areas as fractions of the
        photo size (left, top, right, bottom) - used to blur the text.
        None if the reader is unavailable or failed."""
        if not self.available:
            return None
        try:
            img = path_or_img if hasattr(path_or_img, "size") else image_processing.open_image(path_or_img)
            img = img.copy()
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            results = self._reader.readtext(np.asarray(img))
        except Exception as exc:
            log.warning("Text reading failed: %s", exc)
            return None
        # reading order: top to bottom, then left to right
        results = sorted(results, key=lambda r: (round(r[0][0][1] / 20), r[0][0][0]))
        kept = [(box, text) for box, text, conf in results if conf >= MIN_CONFIDENCE and text.strip()]
        width, height = img.size
        boxes = []
        for box, _text in kept:
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            boxes.append((min(xs) / width, min(ys) / height, max(xs) / width, max(ys) / height))
        return " ".join(text for _box, text in kept)[:MAX_TEXT_LENGTH], boxes


def blur_regions(img, boxes, padding=0.02):
    """Copy of the photo with every text box (fractions of the size) blurred
    so strongly that names and numbers cannot be read."""
    out = img.copy()
    width, height = out.size
    radius = max(8, min(width, height) // 25)
    for left, top, right, bottom in boxes:
        box = (max(0, int((left - padding) * width)), max(0, int((top - padding) * height)),
               min(width, int((right + padding) * width)), min(height, int((bottom + padding) * height)))
        if box[2] > box[0] and box[3] > box[1]:
            out.paste(out.crop(box).filter(ImageFilter.GaussianBlur(radius)), box)
    return out


_reader = None
_reader_lock = threading.Lock()


def get_text_reader():
    global _reader
    with _reader_lock:
        if _reader is None:
            enabled = os.environ.get("FINDIT_DISABLE_MODELS", "0").lower() not in ("1", "true", "yes")
            _reader = TextReader(os.environ.get("FINDIT_OCR", "easyocr"), enabled=enabled)
        return _reader


def set_text_reader(reader):
    global _reader
    with _reader_lock:
        _reader = reader
