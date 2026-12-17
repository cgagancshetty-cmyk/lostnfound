"""Hidden details on found items, and checking an owner's description of them.

Why
    If possible owners could see the photo of a found item, anyone could
    describe it back and claim it. FindIT therefore hides the photo and keeps a
    few *hidden details* that only the real owner is likely to know, such as
    "a Spider-Man keychain", "a BMW logo" or "an orange tag". A claimant has to
    describe the item in their own words; only then is the photo shown.

Where the details come from (no new model)
    1. CLIP, the image model FindIT already uses, compares the photo with short
       sentences, one per option, *plus* "nothing special" sentences, inside a
       group of options that exclude each other (e.g. which character is on the
       keychain). A detail is kept only if one option clearly wins. Measured on
       real photos: no false character on any key photo without one (max 0.24);
       a Spider-Man figure on keys scored 0.62-0.96.
    2. Text read on the photo (OCR) - a name, roll number or word on the item.
    3. A private note the finder can type ("there is a small dent on the cap").
    The last two are plain keyword rules in services/verification.py and in
    ``check_claim`` below.

Strong and weak details
    A character, a logo, text on the item and words from the finder's note are
    *strong*: one correct one verifies. A tag colour is *weak* (only 8 options,
    easy to guess, and a red keychain can look like a red tag): it never
    verifies on its own and a different colour never counts against a claim.
"""
import re
from dataclasses import dataclass, field

import numpy as np

from .ocr import GENERIC_WORDS, distinctive, same_token, tokens

CHARACTERS = ["Spider-Man", "Batman", "Iron Man", "Captain America", "Hulk", "Groot", "Venom", "Mickey Mouse",
              "Hello Kitty", "Pikachu", "Doraemon", "a Minion", "a teddy bear"]
CAR_LOGOS = ["BMW", "Audi", "Mercedes-Benz", "Toyota", "Honda", "Hyundai", "Maruti Suzuki", "Volkswagen", "Kia",
             "Tata"]
TAG_COLOURS = ["orange", "yellow", "red", "blue", "green", "purple", "white", "pink"]

# What CLIP should call the item in the prompts.
NOUNS = {
    "keys": "keys", "bag": "a backpack", "water_bottle": "a water bottle", "books": "a notebook",
    "wallet": "a wallet", "earphones": "an earbuds case", "phone": "a phone", "calculator": "a calculator",
    "electronics": "a gadget", "umbrella": "an umbrella", "id_card": "an ID card", "stationery": "a pencil box",
}

# Minimum winning probability. Key prompts were calibrated on real key photos;
# "sticker or print" prompts on other items gave a few colour-driven false
# characters at 0.6-0.75 (blue items -> Doraemon), so they need 0.8.
KEYS_THRESHOLD = 0.6
OTHER_THRESHOLD = 0.8


@dataclass
class DetailGroup:
    name: str            # character | logo | tag
    options: list
    template: str        # "{n}" = the item noun, "{d}" = the option
    nones: list          # "nothing special" sentences
    threshold: float
    strong: bool = True


def groups_for(category):
    """Detail groups that make sense for an item category."""
    noun = NOUNS.get(category)
    if noun is None:
        return []
    if category == "keys":
        return [
            DetailGroup("character", CHARACTERS, "a photo of {n} with a {d} keychain",
                        ["a photo of {n}", "a photo of {n} with a plain keychain", "a photo of {n} with a tag"],
                        KEYS_THRESHOLD),
            DetailGroup("logo", CAR_LOGOS, "a photo of {n} with a {d} logo",
                        ["a photo of {n}", "a photo of {n} with no logo"], KEYS_THRESHOLD),
            DetailGroup("tag", TAG_COLOURS, "a photo of {n} with a {d} tag",
                        ["a photo of {n}", "a photo of {n} with no tag"], KEYS_THRESHOLD, strong=False),
        ]
    result = [DetailGroup("character", CHARACTERS, "a photo of {n} with a {d} sticker or print",
                          ["a photo of {n}", "a photo of plain {n}", "a photo of {n} with a logo"],
                          OTHER_THRESHOLD)]
    if category in ("id_card", "bag"):
        word = "lanyard" if category == "id_card" else "tag"
        result.append(DetailGroup("tag", TAG_COLOURS, "a photo of {n} with a {d} " + word,
                                  ["a photo of {n}", f"a photo of {{n}} with no {word}"],
                                  OTHER_THRESHOLD, strong=False))
    return result


def prompts_for(group, category):
    noun = NOUNS[category]
    return ([group.template.format(n=noun, d=d) for d in group.options],
            [s.format(n=noun) for s in group.nones])


def detect(image_vector, category, encode_texts):
    """Detect hidden details on a found item.

    image_vector: the CLIP embedding of the photo (normalised).
    encode_texts: function list[str] -> array of normalised CLIP text vectors.
    Returns a list of {"group", "label", "confidence"} (possibly empty).
    """
    if image_vector is None:
        return []
    image_vector = np.asarray(image_vector, dtype=np.float32)
    found = []
    for group in groups_for(category):
        option_prompts, none_prompts = prompts_for(group, category)
        vectors = np.asarray(encode_texts(option_prompts + none_prompts), dtype=np.float32)
        logits = (vectors @ image_vector) * 100.0        # CLIP's temperature, as for categories
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        best = int(np.argmax(probs[:len(group.options)]))
        if probs[best] >= group.threshold:
            found.append({"group": group.name, "label": group.options[best],
                          "confidence": round(float(probs[best]), 3)})
    return found


def describe(detail):
    """Human wording of a detail, e.g. "Spider-Man keychain"."""
    label, group = detail["label"], detail["group"]
    if group == "character":
        return f"{label} keychain / picture"
    if group == "logo":
        return f"{label} logo"
    return f"{label} tag / lanyard"


# ---------------------------------------------------------------------------
# Reading a claim
# ---------------------------------------------------------------------------
# Different ways people write the same option.
ALIASES = {
    "Spider-Man": ["spiderman", "spider man", "spider-man", "spidey", "spider"],
    "Batman": ["batman", "bat man", "bat-man"],
    "Iron Man": ["ironman", "iron man", "iron-man"],
    "Captain America": ["captain america", "cap america", "captain-america"],
    "Hulk": ["hulk"],
    "Groot": ["groot"],
    "Venom": ["venom"],
    "Mickey Mouse": ["mickey", "micky"],
    "Hello Kitty": ["hello kitty", "hellokitty", "kitty"],
    "Pikachu": ["pikachu", "pokemon"],
    "Doraemon": ["doraemon", "doremon"],
    "a Minion": ["minion", "minions"],
    "a teddy bear": ["teddy", "teddy bear"],
    "BMW": ["bmw"],
    "Audi": ["audi"],
    "Mercedes-Benz": ["mercedes", "benz"],
    "Toyota": ["toyota"],
    "Honda": ["honda"],
    "Hyundai": ["hyundai", "hundai"],
    "Maruti Suzuki": ["maruti", "suzuki"],
    "Volkswagen": ["volkswagen", "vw"],
    "Kia": ["kia"],
    "Tata": ["tata"],
}
TAG_WORDS = {"tag", "tags", "label", "lanyard", "ribbon", "strap", "ring", "keychain", "keyring", "chain"}
GUESS_LIMIT = 3          # naming 3+ options of one group = guessing
NOTE_STOP_WORDS = GENERIC_WORDS | {
    # too common in any description to prove anything
    "keychain", "keyring", "chain", "ring", "tag", "sticker", "stickers", "logo", "cover", "strap", "small",
    "big", "large", "little", "old", "new", "near", "side", "top", "bottom", "front", "back", "inside",
    "outside", "there", "has", "have", "had", "its", "it's", "mine", "my", "one", "two", "some", "very",
    "also", "like", "looks", "look", "attached", "written", "scratch", "scratches", "dent", "crack",
    "broken", "used", "plain", "colour", "color", "item", "thing", "which", "what", "when", "where",
    "are", "was", "were", "been", "not", "but", "you", "your", "they", "them", "about",
}
_WORD = re.compile(r"[a-z0-9]+")


def _words(text):
    return _WORD.findall((text or "").lower())


def mentioned_options(text, group):
    """Options of a group named in the text (using the alias lists)."""
    lowered = " " + " ".join(_words(text)) + " "
    found = set()
    if group.name == "tag":
        words = _words(text)
        for i, w in enumerate(words):
            # a colour counts only right next to a tag word: "orange tag", "tag is orange"
            if w in TAG_COLOURS and any(x in TAG_WORDS for x in words[max(0, i - 3):i + 4]):
                found.add(w)
        return found
    for option in group.options:
        for alias in ALIASES.get(option, [option.lower()]):
            if " " + " ".join(_words(alias)) + " " in lowered:
                found.add(option)
                break
    return found


def note_words(note):
    """Words from the finder's private note that could prove ownership."""
    return {w for w in distinctive(tokens(note)) if w not in NOTE_STOP_WORDS and len(w) >= 4}


@dataclass
class ClaimCheck:
    status: str                        # verified | not_verified | cannot_check
    matched: list = field(default_factory=list)          # descriptions of correct details
    contradicted: list = field(default_factory=list)     # group names answered wrongly
    strong_available: int = 0


def check_claim(text, category, details, ocr_text="", finder_note="", burned_groups=(), public_text=""):
    """Compare a claimant's description with the hidden details of a found item.

    burned_groups: groups answered wrongly in an earlier attempt; they can no
        longer prove anything (one guess per kind of detail).
    public_text: text anyone can read (other students' community alerts). A
        detail mentioned there is no secret, so it cannot prove ownership.
    """
    burned = set(burned_groups)
    public_tokens = tokens(public_text)
    matched, contradicted, weak_ok = [], [], False
    by_group = {g.name: g for g in groups_for(category)}
    claim_tokens = tokens(text)

    # 1) guessing: naming many options of a group at once
    for group in by_group.values():
        if group.strong and len(mentioned_options(text, group)) >= GUESS_LIMIT:
            contradicted.append(group.name)

    # 2) details seen by CLIP
    strong_available = 0
    for detail in details or []:
        group = by_group.get(detail["group"])
        if group is None:
            continue
        named = mentioned_options(text, group)
        if not group.strong:
            # a tag colour is only supporting information: easy to guess, and
            # CLIP sometimes takes a red keychain for a red tag, so a different
            # colour never counts against the owner either
            weak_ok = weak_ok or named == {detail["label"]}
            continue
        strong_available += 1
        public = detail["label"] in mentioned_options(public_text, group)
        if detail["label"] in named and not public and group.name not in burned | set(contradicted):
            matched.append(describe(detail))
        if named - {detail["label"]} and group.name not in contradicted:
            contradicted.append(group.name)

    # 3) text read on the photo (ID cards need two words, e.g. name + roll number)
    ocr_words = distinctive(tokens(ocr_text))
    if ocr_words:
        strong_available += 1
        hits = {w for w in ocr_words if any(same_token(w, c) for c in claim_tokens)
                and not any(same_token(w, p) for p in public_tokens)}
        needed = min(2, len(ocr_words)) if category == "id_card" else 1
        if len(hits) >= needed:
            matched.append("text written on the item")

    # 4) the finder's private note
    secret = {w for w in note_words(finder_note) if not any(same_token(w, p) for p in public_tokens)}
    if secret:
        strong_available += 1
        if any(any(same_token(w, c) for c in claim_tokens) for w in secret):
            matched.append("a detail the finder noted")

    if strong_available == 0:
        # nothing secret to ask about (or only a tag colour, which is too easy to guess)
        return ClaimCheck("cannot_check", contradicted=contradicted)
    status = "verified" if matched and not contradicted else "not_verified"
    if weak_ok and matched and not contradicted:
        matched.append("tag / lanyard colour")
    return ClaimCheck(status, matched, contradicted, strong_available)
