"""FindIT hybrid matching engine.

Compares a lost-item report with found-item reports (or the other way
round) and produces an explainable 0-100 similarity score.

    final = sum(weight_i * score_i for every AVAILABLE component)
            / sum(weight_i for every AVAILABLE component) * 100

Components (each scored 0..1):
    text      semantic similarity of the descriptions (Sentence-Transformers / TF-IDF)
    image     visual similarity of the photos (CLIP / handcrafted features)
    colour    same colour = 1, same colour family = 0.7
    category  same category = 1, related category = 0.5
    location  same place = 1, same zone (area of campus) = 0.6, different zone = 0
    time      how soon after the loss the item was found
    ocr       "text on item": words read from the found photo (OCR) that
              match the owner's details, e.g. the name on an ID card

If a component cannot be computed (e.g. one report has no photo) it is left
out and the remaining weights are re-normalised, so missing data neither
helps nor hurts the score.

The score is a weighted *similarity* score for ranking. It is NOT a
calibrated probability that the two items are the same object.

This module is independent of Flask and the database: it only works with
the plain ``ItemFeatures`` objects defined below. See scripts/demo_matching.py.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np

from . import image_processing, ocr, text_processing

# The six main weights add up to 100 %. "ocr" is extra: it only exists when
# text was read from the found item's photo, and the weights are always
# re-normalised over the components that are available.
DEFAULT_WEIGHTS = {
    "text": 0.35, "image": 0.30, "colour": 0.10,
    "category": 0.10, "location": 0.10, "time": 0.05, "ocr": 0.35,
}
COMPONENTS = list(DEFAULT_WEIGHTS)

COMPONENT_LABELS = {
    "text": "Description", "image": "Photo", "colour": "Colour",
    "category": "Category", "location": "Location", "time": "Time", "ocr": "Text on item",
}

# Colours that people often use interchangeably.
COLOUR_FAMILIES = {
    "black": "dark", "navy": "blue", "blue": "blue", "grey": "grey", "silver": "grey",
    "white": "light", "beige": "light", "red": "red", "maroon": "red", "pink": "red",
    "purple": "purple", "green": "green", "yellow": "yellow", "gold": "yellow",
    "orange": "orange", "brown": "brown",
}
COLOUR_ALIASES = {"gray": "grey", "dark blue": "navy", "golden": "gold", "cream": "beige",
                  "multi": "multicolour", "multicolor": "multicolour", "multi-colour": "multicolour",
                  "transparent": "white", "clear": "white", "violet": "purple", "rose gold": "pink"}

# Categories that are easily confused with each other.
RELATED_CATEGORIES = [
    {"earphones", "electronics"},
    {"phone", "electronics"},
    {"watch", "electronics"},
    {"calculator", "electronics"},
    {"wallet", "id_card"},
    {"wallet", "bag"},
    {"books", "stationery"},
    {"keys", "wallet"},
]


@dataclass
class LocationInfo:
    name: str
    zone: str = ""   # area of campus, e.g. "Academic", "Hostel"


@dataclass
class ItemFeatures:
    """Everything the engine needs to know about one report."""
    report_id: int
    kind: str                                   # "lost" or "found"
    text: str
    category: Optional[str] = None
    colour: Optional[str] = None
    location: Optional[LocationInfo] = None
    event_time: Optional[datetime] = None       # lost_at / found_at
    text_embedding: Optional[np.ndarray] = None
    image_embedding: Optional[np.ndarray] = None
    image_embedding_model: Optional[str] = None
    title: str = ""
    ocr_text: str = ""          # text read from this report's photo (private)
    private_text: str = ""      # lost reports: owner's name, student ID, private details (never displayed)


@dataclass
class MatchConfig:
    weights: Dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    high_threshold: float = 80
    possible_threshold: float = 60
    time_window_days: float = 30
    time_grace_hours: float = 24     # tolerate inaccurate times ("found" slightly before "lost")
    # ID cards: what the text on the card proves overrides the weighted score.
    id_usn_score: float = 100        # USN matches: it belongs to one student only
    id_name_score: float = 85        # name matches (at least this score)
    id_address_score: float = 55     # only the college / city matches
    id_conflict_cap: float = 30      # a different USN: someone else's card (at most this score)

    def normalised_weights(self):
        clean = {k: max(0.0, float(self.weights.get(k, 0))) for k in COMPONENTS}
        total = sum(clean.values()) or 1.0
        return {k: v / total for k, v in clean.items()}


@dataclass
class MatchResult:
    lost_id: int
    found_id: int
    score: float                                  # 0-100
    level: str                                    # high | possible | low
    components: Dict[str, Optional[float]]        # 0..1 or None (missing)
    used_weights: Dict[str, float]                # re-normalised weights actually applied
    reasons: List[dict]
    engine_info: str = ""
    id_evidence: Optional[str] = None             # ID cards: usn | name | address | conflict


# ---------------------------------------------------------------------------
# Individual similarity functions (each returns 0..1 or None when unknown)
# ---------------------------------------------------------------------------
def normalise_colour(colour):
    if not colour:
        return None
    c = colour.strip().lower()
    return COLOUR_ALIASES.get(c, c) or None


def colour_similarity(a, b):
    a, b = normalise_colour(a), normalise_colour(b)
    if not a or not b:
        return None
    if a == b:
        return 1.0
    if "multicolour" in (a, b):
        return 0.3
    if COLOUR_FAMILIES.get(a) and COLOUR_FAMILIES.get(a) == COLOUR_FAMILIES.get(b):
        return 0.7
    return 0.0


def category_similarity(a, b):
    if not a or not b or a == "other" or b == "other":
        return None   # "other" tells us nothing
    if a == b:
        return 1.0
    if {a, b} in RELATED_CATEGORIES:
        return 0.5
    return 0.0


SAME_ZONE_SCORE = 0.6     # different places in the same area of campus (e.g. Canteen and Juice Corner)


def location_similarity(a: Optional[LocationInfo], b: Optional[LocationInfo]):
    """1.0 for the same place, SAME_ZONE_SCORE for two places in the same
    zone (area of campus), 0.0 for places in different zones."""
    if a is None or b is None:
        return None
    if a.name == b.name:
        return 1.0
    if a.zone and a.zone == b.zone:
        return SAME_ZONE_SCORE
    return 0.0


def time_similarity(lost_time, found_time, window_days, grace_hours):
    """1.0 if found within 2 days of the loss, decreasing linearly to 0 at
    ``window_days``. An item cannot be found long before it was lost, so a
    found time more than ``grace_hours`` before the lost time scores 0."""
    if lost_time is None or found_time is None:
        return None
    hours = (found_time - lost_time).total_seconds() / 3600
    if hours < -grace_hours:
        return 0.0
    days = max(0.0, hours / 24)
    if days <= 2:
        return 1.0
    return round(max(0.0, 1.0 - (days - 2) / max(1.0, window_days - 2)), 4)


def symmetric_time_similarity(t1, t2, window_days):
    """For duplicate detection between two reports of the same type."""
    if t1 is None or t2 is None:
        return None
    days = abs((t1 - t2).total_seconds()) / 86400
    return 1.0 if days <= 1 else round(max(0.0, 1.0 - (days - 1) / max(1.0, window_days)), 4)


def text_on_item_score(lost: ItemFeatures, found: ItemFeatures):
    """Words read from the found photo vs everything known about the owner."""
    if not found.ocr_text:
        return None
    is_id_card = "id_card" in (lost.category, found.category)
    if is_id_card:
        # An ID card identifies a person: compare with the owner's name,
        # student ID, private details and the lost report itself (students
        # often type the name on the card in the description). Words printed
        # on every card ("CSE", "student", ...) never count as a match, and
        # from the description only long words or codes count, so a college
        # short form like "BIT" (on every card of that college) does not.
        described = [w for w in ocr.tokens(lost.text) if len(w) >= 5 or ocr.is_code(w)]
        owner_side = " ".join([lost.private_text or ""] + described)
    else:
        owner_side = " ".join((lost.text or "", lost.ocr_text or "", lost.private_text or ""))
    return ocr.text_on_item_similarity(found.ocr_text, owner_side, is_id_card)


# ---------------------------------------------------------------------------
# The engine
# ---------------------------------------------------------------------------
class MatchingEngine:
    def __init__(self, config: Optional[MatchConfig] = None, text_encoder=None, image_encoder=None):
        self.config = config or MatchConfig()
        self.text_encoder = text_encoder or text_processing.get_text_encoder()
        self.image_encoder = image_encoder or image_processing.get_image_encoder()

    # ----- helpers --------------------------------------------------------
    def level_for(self, score):
        if score >= self.config.high_threshold:
            return "high"
        if score >= self.config.possible_threshold:
            return "possible"
        return "low"

    def engine_info(self):
        return f"text={self.text_encoder.backend_label}; image={self.image_encoder.backend_label}"

    def _text_scores(self, query: ItemFeatures, candidates: List[ItemFeatures]):
        raw, backend = self.text_encoder.similarities(
            query.text, [c.text for c in candidates],
            query_vec=query.text_embedding,
            candidate_vecs=[c.text_embedding for c in candidates],
        )
        return [text_processing.rescale(r, backend) if (query.text and c.text) else None
                for r, c in zip(raw, candidates)]

    def _image_score(self, a: ItemFeatures, b: ItemFeatures):
        if a.image_embedding is None or b.image_embedding is None:
            return None
        # Embeddings from different models live in different spaces.
        if a.image_embedding_model and b.image_embedding_model and \
                a.image_embedding_model != b.image_embedding_model:
            return None
        raw = image_processing.cosine(a.image_embedding, b.image_embedding)
        if raw is None:
            return None
        backend = (a.image_embedding_model or "handcrafted").split(":")[0]
        return image_processing.rescale(raw, backend)

    # ----- scoring --------------------------------------------------------
    def combine(self, components: Dict[str, Optional[float]]):
        """Weighted average over the components that are available."""
        weights = self.config.normalised_weights()
        available = {k: w for k, w in weights.items() if components.get(k) is not None and w > 0}
        total = sum(available.values())
        if total == 0:
            return 0.0, {}
        used = {k: w / total for k, w in available.items()}
        score = sum(used[k] * components[k] for k in used) * 100
        return round(score, 1), used

    def score_pair(self, lost: ItemFeatures, found: ItemFeatures, text_score=None) -> MatchResult:
        if text_score is None:
            text_score = self._text_scores(lost, [found])[0]
        components = {
            "text": text_score,
            "image": self._image_score(lost, found),
            "colour": colour_similarity(lost.colour, found.colour),
            "category": category_similarity(lost.category, found.category),
            "location": location_similarity(lost.location, found.location),
            "time": time_similarity(lost.event_time, found.event_time,
                                    self.config.time_window_days, self.config.time_grace_hours),
            "ocr": text_on_item_score(lost, found),
        }
        score, used = self.combine(components)
        evidence = None
        if "id_card" in (lost.category, found.category) and found.ocr_text:
            evidence = ocr.id_card_evidence(found.ocr_text, lost.private_text, lost.text)
            score = self.apply_id_card_rule(score, evidence)
        return MatchResult(
            lost_id=lost.report_id, found_id=found.report_id, score=score, level=self.level_for(score),
            components=components, used_weights=used,
            reasons=explain(components, lost, found, evidence), engine_info=self.engine_info(),
            id_evidence=evidence,
        )

    def apply_id_card_rule(self, score, evidence):
        """An ID card names its owner, so what its text proves beats the
        weighted average of description, colour, time and so on."""
        c = self.config
        if evidence == "usn":
            return float(c.id_usn_score)
        if evidence == "name":
            return max(score, float(c.id_name_score))
        if evidence == "address":
            return float(c.id_address_score)
        if evidence == "conflict":
            return min(score, float(c.id_conflict_cap))
        return score

    def match(self, query: ItemFeatures, candidates: List[ItemFeatures]) -> List[MatchResult]:
        """Score a new report against all candidate reports of the opposite
        type. Returns results sorted by score (best first)."""
        if not candidates:
            return []
        text_scores = self._text_scores(query, candidates)
        results = []
        for cand, t_score in zip(candidates, text_scores):
            lost, found = (query, cand) if query.kind == "lost" else (cand, query)
            results.append(self.score_pair(lost, found, text_score=t_score))
        results.sort(key=lambda r: r.score, reverse=True)
        return results

    def duplicate_scores(self, query: ItemFeatures, others: List[ItemFeatures]):
        """Similarity between reports of the SAME type (duplicate detection).
        Returns list of (other_report_id, score) sorted best first."""
        if not others:
            return []
        text_scores = self._text_scores(query, others)
        out = []
        for other, t_score in zip(others, text_scores):
            components = {
                "text": t_score,
                "image": self._image_score(query, other),
                "colour": colour_similarity(query.colour, other.colour),
                "category": category_similarity(query.category, other.category),
                "location": location_similarity(query.location, other.location),
                "time": symmetric_time_similarity(query.event_time, other.event_time,
                                                  self.config.time_window_days),
            }
            score, _ = self.combine(components)
            out.append((other.report_id, score))
        out.sort(key=lambda p: p[1], reverse=True)
        return out


# ---------------------------------------------------------------------------
# Explanations
# ---------------------------------------------------------------------------
ID_CARD_REASONS = {
    "usn": ("The USN on the ID card matches the owner's USN. A USN belongs to one student only, "
            "so this counts as a 100% match.", True),
    "name": ("The name on the ID card matches the owner's name.", True),
    "address": ("Only the college or city on the ID card matches; the name and USN do not.", None),
    "conflict": ("The USN on the ID card is different from the owner's USN, so it is someone else's card.",
                 False),
}


def explain(components, lost: ItemFeatures, found: ItemFeatures, id_evidence=None):
    """Human-readable reasons for a score. Each reason is a dict with the
    component, its score, a sentence and whether it supports the match.
    The words read from a card are never quoted: they are a name or USN."""
    reasons = []
    if id_evidence in ID_CARD_REASONS:
        text, positive = ID_CARD_REASONS[id_evidence]
        reasons.append({"component": "ocr", "score": components.get("ocr"), "text": text,
                        "positive": positive})

    def add(component, text, positive):
        value = components.get(component)
        reasons.append({"component": component, "score": None if value is None else round(value, 2),
                        "text": text, "positive": positive})

    t = components.get("text")
    if t is not None:
        if t >= 0.75:
            add("text", "Very similar item descriptions.", True)
        elif t >= 0.45:
            add("text", "Similar item descriptions.", True)
        else:
            add("text", "Descriptions are not very similar.", False)

    i = components.get("image")
    if i is not None:
        if i >= 0.7:
            add("image", "Photos look visually very similar.", True)
        elif i >= 0.4:
            add("image", "Photos share some visual features.", True)
        else:
            add("image", "Photos look different.", False)
    else:
        add("image", "Photo comparison skipped (a photo is missing on one side).", None)

    c = components.get("colour")
    if c is not None:
        if c == 1.0:
            add("colour", f"Same colour ({normalise_colour(lost.colour)}).", True)
        elif c >= 0.5:
            add("colour", f"Similar colour ({lost.colour} vs {found.colour}).", True)
        else:
            add("colour", f"Different colour ({lost.colour} vs {found.colour}).", False)

    cat = components.get("category")
    if cat is not None:
        if cat == 1.0:
            add("category", "Same category.", True)
        elif cat > 0:
            add("category", "Related categories.", True)
        else:
            add("category", "Different categories.", False)

    loc = components.get("location")
    if loc is not None:
        if loc == 1.0:
            add("location", f"Reported at the same location ({lost.location.name}).", True)
        elif loc > 0:
            add("location", f"Nearby reported locations ({lost.location.name} and "
                            f"{found.location.name}, both in the {lost.location.zone} area).", True)
        else:
            add("location", f"Reported in different areas of campus ({lost.location.name} and "
                            f"{found.location.name}).", False)

    if loc is None and lost.location is None:
        add("location", "Location left out: the owner is not sure where it was lost.", None)

    o = components.get("ocr")
    if o is not None and id_evidence not in ID_CARD_REASONS:
        # Never mention the words themselves: they may be a name or roll number.
        if o >= 0.66:
            add("ocr", "Text written on the found item matches the owner's details.", True)
        elif o > 0:
            add("ocr", "Only part of the text on the found item matches the owner's details.", None)
        else:
            add("ocr", "Text on the found item does not match the owner's details.", False)

    tm = components.get("time")
    if tm is not None and lost.event_time and found.event_time:
        hours = (found.event_time - lost.event_time).total_seconds() / 3600
        if tm == 0 and hours < 0:
            add("time", "Item was reported found before it was lost.", False)
        elif tm >= 0.7:
            add("time", _time_phrase(hours), True)
        else:
            add("time", _time_phrase(hours) + " (a long gap).", False)
    return reasons


def _time_phrase(hours):
    if hours < 0:
        return "Found around the time it was lost."
    if hours < 24:
        return f"Found within {max(1, int(round(hours)))} hour(s) of being lost."
    return f"Found {int(round(hours / 24))} day(s) after being lost."
