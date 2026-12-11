"""Text processing: build searchable text and measure semantic similarity.

Primary backend
    Sentence Transformers ``all-MiniLM-L6-v2`` (~90 MB, runs on CPU). Every
    description becomes a 384-dimensional vector; similar meanings give
    vectors that point in similar directions (high cosine similarity), even
    when the words differ ("earbuds" vs "earphones").

Fallback backend (used automatically when the model cannot be loaded)
    TF-IDF vectors (scikit-learn) on word n-grams plus character n-grams,
    after mapping common campus synonyms to one canonical word. This is a
    classical information-retrieval method: weaker than embeddings, but it
    works offline with no download.

This module does not import Flask, so it can be used and tested on its own.
"""
import logging
import os
import re
import threading

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

log = logging.getLogger(__name__)

DEFAULT_TEXT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# Raw cosine similarities are not spread over 0..1. Two unrelated sentences
# still score ~0.1 with MiniLM, and near-paraphrases score ~0.8. We linearly
# rescale [floor, ceiling] -> [0, 1] per backend so the final percentage is
# easier to read. These values were chosen by inspecting example pairs; they
# are heuristics, not a statistical calibration.
RESCALE = {
    "semantic": (0.20, 0.80),
    "tfidf": (0.05, 0.65),
}

# Synonyms used ONLY by the TF-IDF fallback (the semantic model learns these itself).
SYNONYMS = {
    "earphone": ["earphones", "earbud", "earbuds", "headphone", "headphones", "headset",
                 "airpods", "airpod", "buds", "tws", "iems", "neckband"],
    "wireless": ["bluetooth", "bt", "cordless"],
    "case": ["box", "pouch", "cover", "casing", "holder"],
    "bottle": ["flask", "sipper", "tumbler", "thermos"],
    "bag": ["backpack", "rucksack", "satchel", "handbag", "sling", "tote"],
    "wallet": ["purse", "billfold", "cardholder"],
    "book": ["notebook", "textbook", "copy", "diary", "register", "journal"],
    "card": ["idcard", "badge"],
    "key": ["keys", "keychain", "keyring"],
    "phone": ["mobile", "smartphone", "cellphone", "iphone"],
    "charger": ["adapter", "cable", "powerbank"],
    "watch": ["smartwatch", "wristwatch", "band"],
    "spectacles": ["glasses", "specs", "eyeglasses", "sunglasses"],
    "calculator": ["calc", "fx991", "casio"],
    "grey": ["gray"],
    "black": ["dark"],
}
_SYNONYM_LOOKUP = {alt: canon for canon, alts in SYNONYMS.items() for alt in alts}
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def build_search_text(item_name="", category_label="", colour="", brand="", description="", extra=""):
    """Combine the report fields into one sentence-like text for the model.

    Location and time are deliberately left out: they are scored separately
    by the matching engine and should not be counted twice.
    """
    parts = []
    if colour and colour.lower() not in (item_name or "").lower():
        parts.append(f"{colour} {item_name}".strip())
    else:
        parts.append(item_name or "")
    if category_label:
        parts.append(f"Category: {category_label}")
    if brand:
        parts.append(f"Brand: {brand}")
    if description:
        parts.append(description)
    if extra:
        parts.append(extra)
    text = ". ".join(p.strip().rstrip(".") for p in parts if p and p.strip())
    return re.sub(r"\s+", " ", text).strip()


def normalise_for_tfidf(text):
    tokens = _TOKEN_RE.findall((text or "").lower())
    out = []
    for tok in tokens:
        if tok in ENGLISH_STOP_WORDS:
            continue
        out.append(_SYNONYM_LOOKUP.get(tok, tok))
    return " ".join(out)


def rescale(raw, backend):
    floor, ceiling = RESCALE.get(backend, (0.0, 1.0))
    value = (raw - floor) / (ceiling - floor)
    return float(min(1.0, max(0.0, value)))


class TextEncoder:
    """Loads the sentence-transformer model once (lazily) and falls back to
    TF-IDF if it is unavailable."""

    def __init__(self, model_name=DEFAULT_TEXT_MODEL, enabled=True):
        self.model_name = model_name
        self.enabled = enabled
        self._model = None
        self._load_attempted = False
        self._lock = threading.Lock()
        self.load_error = None

    # ----- model loading -------------------------------------------------
    def _load(self):
        with self._lock:
            if self._load_attempted:
                return
            self._load_attempted = True
            if not self.enabled:
                self.load_error = "Pretrained models disabled by configuration."
                return
            try:
                from sentence_transformers import SentenceTransformer  # heavy import, done lazily
                log.info("Loading text model %s ...", self.model_name)
                self._model = SentenceTransformer(self.model_name, device="cpu")
                log.info("Text model loaded.")
            except Exception as exc:  # ImportError, no internet, corrupted cache, ...
                self.load_error = f"{type(exc).__name__}: {exc}"
                log.warning("Could not load text model '%s' (%s). Falling back to TF-IDF similarity.",
                            self.model_name, self.load_error)
                self._model = None

    @property
    def is_semantic(self):
        self._load()
        return self._model is not None

    @property
    def backend(self):
        return "semantic" if self.is_semantic else "tfidf"

    @property
    def backend_label(self):
        return f"Sentence-Transformers ({self.model_name})" if self.is_semantic else "TF-IDF fallback"

    # ----- public API ----------------------------------------------------
    def encode(self, texts):
        """Return an (n, d) array of L2-normalised embeddings, or None if
        only the TF-IDF fallback is available (TF-IDF vectors depend on the
        whole corpus, so they are computed at comparison time instead)."""
        if not self.is_semantic:
            return None
        vectors = self._model.encode(list(texts), normalize_embeddings=True,
                                     convert_to_numpy=True, show_progress_bar=False)
        return np.asarray(vectors, dtype=np.float32)

    def similarities(self, query_text, candidate_texts, query_vec=None, candidate_vecs=None):
        """Cosine similarity between one query text and many candidates.

        Returns (list_of_raw_cosines, backend_name). Cached vectors are used
        when given (and must come from the current model); missing ones are
        computed on the fly.
        """
        if not candidate_texts:
            return [], self.backend
        if self.is_semantic:
            if query_vec is None:
                query_vec = self.encode([query_text])[0]
            vecs = list(candidate_vecs) if candidate_vecs is not None else [None] * len(candidate_texts)
            missing = [i for i, v in enumerate(vecs) if v is None]
            if missing:
                fresh = self.encode([candidate_texts[i] for i in missing])
                for i, v in zip(missing, fresh):
                    vecs[i] = v
            matrix = np.vstack(vecs)
            sims = cosine_similarity(np.asarray(query_vec).reshape(1, -1), matrix)[0]
            return [float(s) for s in sims], "semantic"
        return tfidf_similarities(query_text, candidate_texts), "tfidf"


def tfidf_similarities(query_text, candidate_texts):
    """Average of word-level and character-level TF-IDF cosine similarity."""
    docs = [normalise_for_tfidf(query_text)] + [normalise_for_tfidf(t) for t in candidate_texts]
    if not any(docs):
        return [0.0] * len(candidate_texts)
    scores = np.zeros(len(candidate_texts))
    n_parts = 0
    for vectorizer in (
        TfidfVectorizer(analyzer="word", ngram_range=(1, 2), sublinear_tf=True),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True),
    ):
        try:
            matrix = vectorizer.fit_transform(docs)
        except ValueError:  # empty vocabulary (e.g. all stop words)
            continue
        scores += cosine_similarity(matrix[0], matrix[1:])[0]
        n_parts += 1
    if n_parts == 0:
        return [0.0] * len(candidate_texts)
    return [float(s) for s in scores / n_parts]


# ----- shared singleton ---------------------------------------------------
_encoder = None
_encoder_lock = threading.Lock()


def get_text_encoder(model_name=None, enabled=None):
    """Return the process-wide TextEncoder (models are expensive to load)."""
    global _encoder
    with _encoder_lock:
        if _encoder is None:
            if enabled is None:
                enabled = os.environ.get("FINDIT_DISABLE_MODELS", "0").lower() not in ("1", "true", "yes")
            _encoder = TextEncoder(model_name or DEFAULT_TEXT_MODEL, enabled=enabled)
        return _encoder


def set_text_encoder(encoder):
    """Replace the shared encoder (used by tests and by the app factory)."""
    global _encoder
    with _encoder_lock:
        _encoder = encoder
