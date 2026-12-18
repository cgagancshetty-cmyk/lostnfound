"""Describing an item from its photo: material, shape, type, lid, strap ...

Uses CLIP zero-shot, exactly like the category suggestion: for each *group* of
options that exclude each other (e.g. what a bottle is made of) the photo is
compared with one sentence per option, the similarities become probabilities
(softmax), and the winning option is used only if it is clearly ahead
(>= MIN_CONFIDENCE). Unsure groups are simply left out.

The result fills in the description, so a student can just upload a photo:
    "Blue stainless steel water bottle, tall and slim, with a flip-top lid"

The bottle's shape (tall and slim / short and wide) is measured from the
object's outline instead (``outline_shape``), which needs no model.

What a photo cannot tell
    The real size (a photo has no scale: a 500 ml bottle close up looks like a
    1 litre bottle far away), the exact brand model, or who owns the item.
"""
import numpy as np

from .image_processing import NAMED_COLOURS, _foreground_mask

MIN_CONFIDENCE = 0.6

# category -> (noun used in the description, [groups])
# group = (name, placement, [(label, sentence for CLIP)])
#   placement "before": adjective before the noun   ("stainless steel water bottle")
#   placement "after":  phrase after the noun       ("..., with a flip-top lid")
#   placement "noun":   replaces the noun           ("wireless earbuds in a charging case")
ATTRIBUTES = {
    "water_bottle": ("water bottle", [
        # (glass was left out: CLIP took clear plastic bottles for glass)
        ("material", "before", [("stainless steel", "a stainless steel water bottle"),
                                ("plastic", "a plastic water bottle")]),
        ("lid", "after", [("with a screw cap", "a water bottle with a screw cap"),
                          ("with a flip-top lid", "a water bottle with a flip-top lid"),
                          ("with a straw lid", "a water bottle with a straw lid"),
                          ("with a sports sipper cap", "a water bottle with a sports sipper cap"),
                          ("with a carry loop", "a water bottle with a carry loop on the lid")]),
    ]),
    "bag": ("bag", [
        ("type", "noun", [("backpack", "a backpack"), ("sling bag", "a sling bag"),
                          ("laptop bag", "a laptop bag"), ("tote bag", "a tote bag"),
                          ("handbag", "a handbag")]),
        ("material", "before", [("fabric", "a fabric bag"), ("leather", "a leather bag")]),
    ]),
    "wallet": ("wallet", [
        ("type", "noun", [("bifold wallet", "a bifold wallet"), ("long purse", "a long purse"),
                          ("card holder", "a slim card holder")]),
        ("material", "before", [("leather", "a leather wallet"), ("fabric", "a fabric wallet")]),
    ]),
    "earphones": ("earphones", [
        ("type", "noun", [("wireless earbuds in a charging case", "wireless earbuds in a charging case"),
                          ("wired earphones", "wired earphones with a cable"),
                          ("over-ear headphones", "over-ear headphones"),
                          ("neckband earphones", "neckband bluetooth earphones")]),
    ]),
    "watch": ("watch", [
        ("type", "noun", [("analog watch", "an analog wristwatch with hands"),
                          ("digital watch", "a digital wristwatch"),
                          ("smartwatch", "a smartwatch with a touch screen"),
                          ("fitness band", "a fitness band")]),
        ("strap", "after", [("with a metal strap", "a watch with a metal strap"),
                            ("with a leather strap", "a watch with a leather strap"),
                            ("with a rubber strap", "a watch with a silicone rubber strap")]),
    ]),
    "keys": ("keys", [
        ("type", "noun", [("car key", "a car key remote"), ("bike key", "a motorbike key"),
                          ("bunch of keys", "a bunch of house keys on a ring"),
                          ("single key", "a single key")]),
    ]),
    "calculator": ("calculator", [
        ("type", "noun", [("scientific calculator", "a scientific calculator with many buttons"),
                          ("basic calculator", "a basic calculator with few buttons")]),
    ]),
    "books": ("book", [
        ("type", "noun", [("hardcover book", "a hardcover book"), ("paperback book", "a paperback book"),
                          ("spiral notebook", "a spiral notebook"), ("long notebook", "a long ruled notebook")]),
    ]),
    "umbrella": ("umbrella", [
        ("type", "noun", [("folding umbrella", "a small folding umbrella"),
                          ("long umbrella", "a long umbrella with a curved handle")]),
    ]),
    "spectacles": ("spectacles", [
        ("type", "noun", [("glasses", "prescription glasses with clear lenses"),
                          ("sunglasses", "sunglasses with dark lenses")]),
        ("frame", "after", [("with a thin metal frame", "glasses with a thin metal frame"),
                            ("with a thick plastic frame", "glasses with a thick plastic frame")]),
    ]),
    "phone": ("phone", [
        ("case", "after", [("in a phone case", "a smartphone in a protective case"),
                           ("without a case", "a smartphone without a case")]),
    ]),
    "electronics": ("electronic accessory", [
        ("type", "noun", [("phone charger", "a phone charger adapter"), ("charging cable", "a charging cable"),
                          ("power bank", "a power bank"), ("pen drive", "a USB pen drive"),
                          ("computer mouse", "a computer mouse")]),
    ]),
    "id_card": ("ID card", [
        ("lanyard", "after", [("on a lanyard", "an ID card on a lanyard"),
                              ("in a card holder", "an ID card in a plastic card holder"),
                              ("without a lanyard", "a plain ID card")]),
    ]),
    "clothing": ("clothing", [
        ("type", "noun", [("jacket", "a jacket"), ("hoodie", "a hoodie"), ("sweater", "a sweater"),
                          ("cap", "a cap"), ("scarf", "a scarf")]),
    ]),
    "stationery": ("stationery", [
        ("type", "noun", [("pen", "a pen"), ("pencil box", "a pencil box"), ("geometry box", "a geometry box"),
                          ("pencil pouch", "a pencil pouch")]),
    ]),
}


def detect(image_vector, category, encode_texts):
    """Attributes of the item on the photo.

    image_vector: normalised CLIP embedding of the photo.
    encode_texts: list[str] -> array of normalised CLIP text vectors.
    Returns [{"name", "value", "placement", "confidence"}] for confident groups.
    """
    if image_vector is None or category not in ATTRIBUTES:
        return []
    image_vector = np.asarray(image_vector, dtype=np.float32)
    found = []
    for name, placement, options in ATTRIBUTES[category][1]:
        vectors = np.asarray(encode_texts([f"a photo of {sentence}" for _label, sentence in options]),
                             dtype=np.float32)
        logits = (vectors @ image_vector) * 100.0
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        best = int(np.argmax(probs))
        if probs[best] >= MIN_CONFIDENCE:
            found.append({"name": name, "value": options[best][0], "placement": placement,
                          "confidence": round(float(probs[best]), 3)})
    return found


COLOUR_NAMES = list(dict.fromkeys(name for name, _rgb in NAMED_COLOURS))
COLOUR_CONFIDENCE = 0.5
NEUTRAL_COLOURS = {"black", "grey", "silver", "white"}
NEUTRAL_CONFIDENCE = 0.35    # enough to choose between neutral colours, see choose_colour()


def choose_colour(probabilities, pixel_colour=None):
    """Pick CLIP's colour from {colour: probability}, or None to keep the
    pixel colour.

    * CLIP is at least 50 % sure -> use it.
    * Shading fools pixel counting between black, grey, silver and white
      (matte black headphones under room light count as grey), but it still
      tells a neutral colour from a coloured one. So when the pixels say a
      neutral colour and CLIP's best answer is also neutral, CLIP may decide
      at 35 % if it is twice as sure as its second answer. Measured on 141
      real photos: this fixed 3 (black headphones, a black wallet, silver keys)
      and broke none. Letting CLIP decide *any* colour at 35 % also turned
      black laptops "purple" (screen and background), so that is not done.
    """
    ranked = sorted(probabilities.items(), key=lambda kv: kv[1], reverse=True)
    if not ranked:
        return None
    best, p_best = ranked[0]
    p_second = ranked[1][1] if len(ranked) > 1 else 0.0
    if p_best >= COLOUR_CONFIDENCE:
        return best
    if (pixel_colour in NEUTRAL_COLOURS and best in NEUTRAL_COLOURS
            and p_best >= NEUTRAL_CONFIDENCE and p_best >= 2 * p_second):
        return best
    return None


def clip_colour(image_vector, category, encode_texts, pixel_colour=None):
    """Colour named by CLIP ("a photo of a black water bottle", "... a white
    water bottle", ...), or None to keep the pixel colour (see choose_colour).

    Measured on real photos: counting pixels (detect_dominant_colour) was
    right for 1 of 10 bottles - shading made black look grey and white look
    silver. CLIP was right whenever it was >= 50 % sure, so it is used first
    and the pixel method is the fallback."""
    if image_vector is None:
        return None
    noun = ATTRIBUTES[category][0] if category in ATTRIBUTES else "object"
    vectors = np.asarray(encode_texts([f"a photo of a {c} {noun}" for c in COLOUR_NAMES]), dtype=np.float32)
    logits = (vectors @ np.asarray(image_vector, dtype=np.float32)) * 100.0
    probs = np.exp(logits - logits.max())
    probs /= probs.sum()
    return choose_colour(dict(zip(COLOUR_NAMES, (float(p) for p in probs))), pixel_colour)


SHAPE_CATEGORIES = {"water_bottle"}


def outline_shape(img, category):
    """Shape from the object's outline - plain NumPy, no model.

    The object is separated from the background (pixels that differ from the
    border colour) and its bounding box is measured. Only used when the
    outline is clean: the object fills >= 60 % of its box. CLIP's guesses for
    "tall and slim" were often wrong on real bottle photos; this rule was right
    on every bottle photo with a clean outline.
    """
    if category not in SHAPE_CATEGORIES:
        return None
    small = img.copy()
    small.thumbnail((128, 128))
    mask = _foreground_mask(np.asarray(small, dtype=np.float32), centre_fallback=False)
    ys, xs = np.nonzero(mask)
    if len(ys) == 0 or not 0.02 < mask.mean() < 0.85:
        return None
    height, width = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    if mask.sum() / (height * width) < 0.6:
        return None                       # messy outline: say nothing
    ratio = max(height, width) / min(height, width)
    if ratio >= 2.5:
        value = "tall and slim" if height > width else "long and slim (lying down)"
    elif ratio <= 1.6:
        value = "short and wide"
    else:
        return None
    return {"name": "shape", "value": value, "placement": "after", "confidence": None}


def describe(category, colour=None, attributes=(), fallback_noun="item"):
    """Build a description such as
    "Blue stainless steel water bottle, tall and slim, with a flip-top lid"."""
    noun = ATTRIBUTES[category][0] if category in ATTRIBUTES else fallback_noun
    before, after = [], []
    for attr in attributes:
        if attr["placement"] == "noun":
            noun = attr["value"]
        elif attr["placement"] == "before":
            before.append(attr["value"])
        else:
            after.append(attr["value"])
    if colour == "multicolour":
        before.insert(0, "multicoloured")
    elif colour:
        before.insert(0, colour)
    text = " ".join(before + [noun])
    if after:
        after.sort(key=lambda phrase: phrase.startswith("with"))   # "tall and slim, with a screw cap"
        text += ", " + ", ".join(after)
    return text[0].upper() + text[1:]
