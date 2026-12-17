"""Image processing: validation, visual embeddings, category suggestion and
dominant-colour detection.

Primary backend
    OpenAI CLIP ViT-B/32 loaded through sentence-transformers
    (``clip-ViT-B-32``, ~600 MB, CPU). CLIP maps images *and* text into the
    same vector space, which gives us two things from a single model:
      1. image embeddings -> compare two photos with cosine similarity;
      2. zero-shot classification -> compare a photo with sentences such as
         "a photo of wireless earbuds in a charging case" to suggest a category.

Fallback backend (no download needed)
    A handcrafted global descriptor computed with NumPy/Pillow:
      * HSV colour histogram (what colours are present), and
      * a grid of gradient-orientation histograms (a simplified HOG — rough
        shape/edge information).
    It can tell "a black, round object" from "a blue, rectangular one" but
    it cannot recognise object types, so category suggestion is unavailable.

Colour detection works with both backends (Pillow only).

Important honesty note: neither backend can recognise *ownership* or read
serial numbers. They estimate visual similarity only.
"""
import logging
import os
import threading
from collections import Counter

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

log = logging.getLogger(__name__)

DEFAULT_IMAGE_MODEL = "clip-ViT-B-32"

# Below this confidence a category is only offered as a guess, never auto-filled.
MIN_CATEGORY_CONFIDENCE = 0.40

# Same idea as text: raw cosine values are rescaled to 0..1 (heuristic).
# Two unrelated photos still get ~0.5 with CLIP; near-identical objects ~0.9+.
# Measured with the real model: two photos of the same object ~0.95, different
# objects of a similar style ~0.75-0.80, unrelated natural photos ~0.5.
RESCALE = {
    "clip": (0.65, 0.95),
    "handcrafted": (0.50, 0.90),
}

# Zero-shot prompts -> our category codes. Several prompts per category make
# the suggestion more robust.
ZERO_SHOT_LABELS = [
    ("a student identity card on a lanyard", "id_card"),
    ("a plastic ID card with a photo", "id_card"),
    ("wireless earbuds in a charging case", "earphones"),
    ("wired earphones", "earphones"),
    ("over-ear headphones", "earphones"),
    ("a water bottle", "water_bottle"),
    ("a steel flask or sipper bottle", "water_bottle"),
    ("a textbook", "books"),
    ("a spiral notebook", "books"),
    ("a scientific calculator", "calculator"),
    ("a leather wallet", "wallet"),
    ("a purse", "wallet"),
    ("a bunch of keys on a keyring", "keys"),
    ("a backpack", "bag"),
    ("a handbag or sling bag", "bag"),
    ("a wristwatch", "watch"),
    ("a smartwatch or fitness band", "watch"),
    ("a phone charger and cable", "electronics"),
    ("a power bank", "electronics"),
    ("a USB pen drive", "electronics"),
    ("a computer mouse", "electronics"),
    ("a smartphone", "phone"),
    ("a pair of spectacles", "spectacles"),
    ("a jacket or hoodie", "clothing"),
    ("a pen or pencil box", "stationery"),
    ("an umbrella", "umbrella"),
]

# Reference colours (RGB) -> names used in the forms. Some names have more
# than one reference shade (e.g. light and dark grey).
NAMED_COLOURS = [
    ("black", (25, 25, 25)), ("white", (240, 240, 240)), ("grey", (128, 128, 128)), ("grey", (75, 77, 82)),
    ("silver", (192, 192, 192)), ("blue", (40, 90, 200)), ("blue", (100, 150, 230)), ("navy", (20, 30, 90)),
    ("red", (200, 30, 30)), ("maroon", (120, 20, 30)), ("pink", (240, 140, 180)), ("purple", (120, 60, 160)),
    ("green", (40, 150, 60)), ("green", (20, 80, 40)), ("yellow", (240, 220, 40)), ("orange", (240, 130, 30)),
    ("brown", (120, 75, 40)), ("beige", (220, 200, 160)), ("gold", (200, 160, 50)),
]


def open_image(path_or_file):
    """Open an image, apply EXIF rotation and convert to RGB."""
    # "with" closes the file immediately (important on Windows, where an
    # open file cannot be deleted).
    with Image.open(path_or_file) as img:
        return ImageOps.exif_transpose(img).convert("RGB")


def is_valid_image(file_storage):
    """Check the *content* of an uploaded file really is an image."""
    try:
        pos = file_storage.stream.tell()
        with Image.open(file_storage.stream) as img:
            img.verify()
            fmt = (img.format or "").upper()
        file_storage.stream.seek(pos)
        return fmt in ("JPEG", "PNG", "WEBP")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        try:
            file_storage.stream.seek(0)
        except Exception:
            pass
        return False


def detect_dominant_colour(path_or_img):
    """Estimate the main colour of the object.

    1. Shrink the photo and estimate the background colour from its border.
    2. Keep the pixels that differ clearly from the background (the object);
       if almost nothing differs, use the central part of the photo instead.
    3. Map every kept pixel to the nearest named colour and take the most
       common name ("multicolour" if no colour clearly dominates).
    """
    img = path_or_img if isinstance(path_or_img, Image.Image) else open_image(path_or_img)
    rgb = np.asarray(img.resize((96, 96)), dtype=np.float32)
    mask = _foreground_mask(rgb)
    pixels = rgb[mask]
    if len(pixels) == 0:
        return None
    names = Counter(_nearest_colour_name(tuple(p)) for p in pixels[:: max(1, len(pixels) // 1500)])
    total = sum(names.values())
    (top_name, top_count), = names.most_common(1)
    if len(names) >= 4 and top_count / total < 0.35:
        return "multicolour"
    return top_name


def _foreground_mask(rgb, threshold=40, centre_fallback=True):
    """True for pixels that differ from the background (median border colour).
    If nothing stands out, the centre of the photo is used (unless
    centre_fallback is False: then the mask stays empty)."""
    border = np.concatenate([rgb[:4].reshape(-1, 3), rgb[-4:].reshape(-1, 3),
                             rgb[:, :4].reshape(-1, 3), rgb[:, -4:].reshape(-1, 3)])
    background = np.median(border, axis=0)
    mask = np.linalg.norm(rgb - background, axis=2) > threshold
    if centre_fallback and mask.mean() < 0.03:   # nothing stands out (close-up photo) -> use the centre
        h, w = mask.shape
        mask[:] = False
        mask[h // 5: h - h // 5, w // 5: w - w // 5] = True
    return mask


def _nearest_colour_name(rgb):
    r, g, b = rgb
    best, best_dist = None, float("inf")
    for name, (cr, cg, cb) in NAMED_COLOURS:
        # "redmean" weighted distance: closer to human perception than plain RGB distance
        rmean = (r + cr) / 2
        dist = ((2 + rmean / 256) * (r - cr) ** 2 + 4 * (g - cg) ** 2 + (2 + (255 - rmean) / 256) * (b - cb) ** 2)
        if dist < best_dist:
            best, best_dist = name, dist
    return best


def handcrafted_features(img):
    """Fallback visual descriptor: HSV colour histogram + gradient-orientation grid."""
    img = ImageOps.fit(img, (128, 128))
    # 0) rough background removal: the median colour of the border pixels is
    #    taken as "background"; similar pixels are ignored in the colour histogram.
    foreground = _foreground_mask(np.asarray(img, dtype=np.float32))

    # 1) colour of the object: 8 hue x 3 saturation x 3 value bins
    hsv = np.asarray(img.convert("HSV"), dtype=np.float32)
    h_bins = np.minimum((hsv[..., 0] / 256 * 8).astype(int), 7)
    s_bins = np.minimum((hsv[..., 1] / 256 * 3).astype(int), 2)
    v_bins = np.minimum((hsv[..., 2] / 256 * 3).astype(int), 2)
    bins = (h_bins * 9 + s_bins * 3 + v_bins)[foreground]
    colour_hist = np.bincount(bins.ravel(), minlength=72).astype(np.float32)
    colour_hist /= colour_hist.sum() or 1

    # 2) shape: 9 orientation bins in each cell of a 4x4 grid (simplified HOG)
    gray = np.asarray(img.convert("L"), dtype=np.float32) / 255.0
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = gray[:, 2:] - gray[:, :-2]
    gy[1:-1, :] = gray[2:, :] - gray[:-2, :]
    magnitude = np.hypot(gx, gy)
    angle = (np.degrees(np.arctan2(gy, gx)) % 180) / 20  # 0..9
    a_bins = np.minimum(angle.astype(int), 8)
    hog = []
    cell = 32
    for cy in range(4):
        for cx in range(4):
            sl = (slice(cy * cell, (cy + 1) * cell), slice(cx * cell, (cx + 1) * cell))
            hist = np.bincount(a_bins[sl].ravel(), weights=magnitude[sl].ravel(), minlength=9)
            hog.append(hist)
    hog = np.concatenate(hog).astype(np.float32)
    hog /= np.linalg.norm(hog) or 1

    # sqrt ("Hellinger") makes histograms compare better with cosine similarity
    vec = np.concatenate([np.sqrt(colour_hist) * 1.2, np.sqrt(hog)])
    return (vec / (np.linalg.norm(vec) or 1)).astype(np.float32)


def cosine(a, b):
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    if a.shape != b.shape:
        return None
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
    return float(np.dot(a, b) / denom)


def rescale(raw, backend):
    floor, ceiling = RESCALE.get(backend, (0.0, 1.0))
    return float(min(1.0, max(0.0, (raw - floor) / (ceiling - floor))))


class ImageEncoder:
    def __init__(self, model_name=DEFAULT_IMAGE_MODEL, enabled=True):
        self.model_name = model_name
        self.enabled = enabled and model_name.lower() not in ("", "none", "fallback")
        self._model = None
        self._label_vecs = None
        self._text_cache = {}          # sentence -> CLIP vector
        self._load_attempted = False
        self._lock = threading.Lock()
        self.load_error = None

    def _load(self):
        with self._lock:
            if self._load_attempted:
                return
            self._load_attempted = True
            if not self.enabled:
                self.load_error = "Pretrained image model disabled by configuration."
                return
            try:
                from sentence_transformers import SentenceTransformer
                log.info("Loading image model %s ...", self.model_name)
                self._model = SentenceTransformer(self.model_name, device="cpu")
                prompts = [f"a photo of {text}" for text, _ in ZERO_SHOT_LABELS]
                self._label_vecs = self._model.encode(prompts, normalize_embeddings=True,
                                                      convert_to_numpy=True, show_progress_bar=False)
                log.info("Image model loaded.")
            except Exception as exc:
                self.load_error = f"{type(exc).__name__}: {exc}"
                log.warning("Could not load image model '%s' (%s). Using handcrafted image features.",
                            self.model_name, self.load_error)
                self._model = None

    @property
    def is_pretrained(self):
        self._load()
        return self._model is not None

    @property
    def backend(self):
        return "clip" if self.is_pretrained else "handcrafted"

    @property
    def model_id(self):
        """Stored next to cached embeddings so stale vectors can be detected."""
        return f"clip:{self.model_name}" if self.is_pretrained else "handcrafted:v1"

    @property
    def backend_label(self):
        return f"CLIP ({self.model_name})" if self.is_pretrained else "Handcrafted colour+edge features (fallback)"

    def embed(self, path_or_img):
        img = path_or_img if isinstance(path_or_img, Image.Image) else open_image(path_or_img)
        if self.is_pretrained:
            vec = self._model.encode([img], normalize_embeddings=True, convert_to_numpy=True,
                                     show_progress_bar=False)[0]
            return np.asarray(vec, dtype=np.float32)
        return handcrafted_features(img)

    def encode_texts(self, texts):
        """CLIP vectors for sentences (cached: the same prompts are used for
        every photo). None when no pretrained model is loaded."""
        if not self.is_pretrained:
            return None
        cache = self._text_cache
        missing = [t for t in texts if t not in cache]
        if missing:
            vecs = self._model.encode(missing, normalize_embeddings=True, convert_to_numpy=True,
                                      show_progress_bar=False)
            cache.update(zip(missing, np.asarray(vecs, dtype=np.float32)))
        return np.vstack([cache[t] for t in texts])

    def suggest_categories(self, path_or_img, top_k=3, image_vector=None):
        """Zero-shot category suggestions: list of (category, confidence 0-1,
        matched prompt). Empty list when no pretrained model is available.
        image_vector: the photo's embedding, if already computed."""
        if not self.is_pretrained:
            return []
        img_vec = image_vector if image_vector is not None else self.embed(path_or_img)
        sims = self._label_vecs @ img_vec            # cosine (both normalised)
        logits = sims * 100.0                        # CLIP's learned temperature is ~100
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        totals = {}       # category -> summed probability of its prompts
        best_prompt = {}  # category -> (prompt, probability) of its best prompt
        for (prompt, cat), p in zip(ZERO_SHOT_LABELS, probs):
            totals[cat] = totals.get(cat, 0.0) + float(p)
            if p > best_prompt.get(cat, ("", -1.0))[1]:
                best_prompt[cat] = (prompt, float(p))
        ranked = sorted(totals, key=totals.get, reverse=True)[:top_k]
        return [(cat, round(totals[cat], 3), best_prompt[cat][0]) for cat in ranked]


_encoder = None
_encoder_lock = threading.Lock()


def get_image_encoder(model_name=None, enabled=None):
    global _encoder
    with _encoder_lock:
        if _encoder is None:
            if enabled is None:
                enabled = os.environ.get("FINDIT_DISABLE_MODELS", "0").lower() not in ("1", "true", "yes")
            _encoder = ImageEncoder(model_name or DEFAULT_IMAGE_MODEL, enabled=enabled)
        return _encoder


def set_image_encoder(encoder):
    global _encoder
    with _encoder_lock:
        _encoder = encoder
