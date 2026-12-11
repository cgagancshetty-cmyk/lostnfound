"""Demo data for presentations: ``flask seed-demo``.

Creates three students, an admin and a realistic set of lost/found
reports. Photos are drawn with Pillow (simple illustrations of the items,
with different angles, sizes and backgrounds for the lost and found
versions) so the demo works without downloading any pictures.

Matching runs through the normal service functions, exactly as if the
reports had been submitted through the website.
"""
import os
import random
import uuid
from datetime import datetime, timedelta

from flask import current_app
from PIL import Image, ImageDraw, ImageFilter

from .extensions import db
from .models import CampusLocation, FoundItem, LostItem, User
from .services.alerts import create_or_update_alert
from .services.matching_service import prepare_report, run_matching

DEMO_PASSWORD = "Student123"
ADMIN_PASSWORD = "Admin12345"


# ---------------------------------------------------------------------------
# Simple item illustrations
# ---------------------------------------------------------------------------
def _canvas(bg, size=400):
    img = Image.new("RGB", (size, size), bg)
    return img, ImageDraw.Draw(img)


def draw_item(kind, variant=0, seed=0):
    """Return a PIL image of an item. ``variant`` changes background,
    position, scale and rotation to imitate a different photo of the same
    kind of object."""
    rnd = random.Random(seed)
    backgrounds = [(225, 222, 215), (190, 200, 210), (235, 235, 240), (205, 190, 170)]
    img, d = _canvas(backgrounds[variant % len(backgrounds)])
    dx = rnd.randint(-25, 25)
    dy = rnd.randint(-25, 25)
    s = 1.0 + rnd.uniform(-0.12, 0.12)

    def box(x0, y0, x1, y1):
        cx, cy = 200 + dx, 200 + dy
        return [cx + (x0 - 200) * s, cy + (y0 - 200) * s, cx + (x1 - 200) * s, cy + (y1 - 200) * s]

    if kind == "earbuds":
        d.rounded_rectangle(box(110, 140, 290, 270), radius=int(55 * s), fill=(22, 22, 24))
        d.line(box(110, 200, 290, 200), fill=(70, 70, 75), width=3)
        d.ellipse(box(150, 85, 190, 125), fill=(30, 30, 32))
        d.ellipse(box(215, 85, 255, 125), fill=(30, 30, 32))
        d.ellipse(box(193, 228, 207, 242), fill=(60, 200, 90))
    elif kind == "bottle":
        d.rounded_rectangle(box(160, 110, 240, 330), radius=int(30 * s), fill=(35, 85, 190))
        d.rectangle(box(175, 70, 225, 112), fill=(25, 25, 30))
        d.rectangle(box(160, 190, 240, 215), fill=(200, 205, 215))
    elif kind == "calculator":
        d.rounded_rectangle(box(130, 80, 270, 330), radius=12, fill=(70, 72, 78))
        d.rectangle(box(148, 100, 252, 150), fill=(170, 190, 160))
        for r in range(5):
            for c in range(4):
                x = 150 + c * 26
                y = 170 + r * 30
                d.rounded_rectangle(box(x, y, x + 18, y + 18), radius=4, fill=(30, 30, 34))
    elif kind == "id_card":
        d.rounded_rectangle(box(100, 130, 300, 260), radius=10, fill=(250, 250, 250))
        d.rectangle(box(100, 130, 300, 160), fill=(30, 60, 150))
        d.rectangle(box(115, 172, 165, 235), fill=(160, 140, 120))
        for i in range(3):
            d.rectangle(box(180, 180 + i * 18, 280, 188 + i * 18), fill=(120, 120, 130))
    elif kind == "wallet":
        d.rounded_rectangle(box(110, 140, 290, 260), radius=14, fill=(110, 70, 40))
        d.line(box(200, 140, 200, 260), fill=(80, 50, 30), width=4)
    elif kind == "umbrella":
        d.pieslice(box(90, 110, 310, 330), 180, 360, fill=(20, 20, 25))
        d.line(box(200, 220, 200, 330), fill=(90, 90, 90), width=6)
        d.arc(box(200, 310, 230, 340), 0, 180, fill=(90, 90, 90), width=6)
    else:
        d.ellipse(box(140, 140, 260, 260), fill=(150, 150, 150))

    angle = rnd.uniform(-12, 12)
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=backgrounds[variant % len(backgrounds)])
    return img.filter(ImageFilter.GaussianBlur(0.6))


def save_demo_image(kind, variant, seed):
    folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    name = f"{uuid.uuid4().hex}.jpg"
    draw_item(kind, variant, seed).save(os.path.join(folder, name), "JPEG", quality=88)
    return name


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------
def _user(name, email, role="student", password=DEMO_PASSWORD):
    user = User.query.filter_by(email=email).first()
    if user is None:
        user = User(name=name, email=email, role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
    return user


def _loc(name):
    return CampusLocation.query.filter_by(name=name).first()


def seed_demo(verbose=True):
    if User.query.filter_by(email="aarav@college.edu").first():
        if verbose:
            print("Demo data already present (aarav@college.edu exists). Nothing to do.")
        return
    now = datetime.now().replace(second=0, microsecond=0)
    admin = _user("Campus Admin", "admin@college.edu", role="admin", password=ADMIN_PASSWORD)
    aarav = _user("Aarav Sharma", "aarav@college.edu")
    priya = _user("Priya Nair", "priya@college.edu")
    rahul = _user("Rahul Verma", "rahul@college.edu")
    db.session.commit()

    lost_specs = [
        (aarav, dict(item_name="Wireless earbuds", category="earphones", colour="black", brand="JBL",
                     description="Black JBL wireless earbuds inside a small black charging case with a green light.",
                     identifying_marks="Small scratch on the lid, my initials 'AS' written inside the case.",
                     location="Canteen", lost_at=now - timedelta(days=2, hours=3)), ("earbuds", 0, 11)),
        (priya, dict(item_name="Steel water bottle", category="water_bottle", colour="blue", brand="Milton",
                     description="Blue steel water bottle with a black cap and a grey band in the middle.",
                     identifying_marks="Dent near the bottom, 'Priya' sticker under the cap.",
                     location="Central Library", lost_at=now - timedelta(days=1, hours=5)), ("bottle", 0, 21)),
        (rahul, dict(item_name="Scientific calculator", category="calculator", colour="grey", brand="Casio",
                     description="Casio fx-991EX scientific calculator, grey body with a hard cover.",
                     identifying_marks="Roll number 23CS045 scratched on the back.",
                     location="CSE Department", lost_at=now - timedelta(days=3)), None),
        (priya, dict(item_name="Student ID card", category="id_card", colour="white",
                     description="College ID card with a blue lanyard, CSE 2nd year.",
                     identifying_marks="Name: Priya Nair, roll 23CS112.",
                     location="Seminar Hall", lost_at=now - timedelta(hours=20)), None),
        (aarav, dict(item_name="Brown leather wallet", category="wallet", colour="brown", brand="Woodland",
                     description="Brown leather wallet with a few cards and a metro card.",
                     identifying_marks="Photo of my dog inside.",
                     location="Sports Ground", lost_at=now - timedelta(days=4)), None),
    ]
    found_specs = [
        (rahul, dict(item_name="Bluetooth earphones", category="earphones", colour="black",
                     description="Black Bluetooth earphones with a storage box, found on a table.",
                     location="Juice Corner", found_at=now - timedelta(days=1, hours=20),
                     handover_point="With me (contact via FindIT)"), ("earbuds", 1, 12)),
        (aarav, dict(item_name="Water bottle", category="water_bottle", colour="blue",
                     description="Blue metal bottle left on a reading desk.",
                     location="Central Library", found_at=now - timedelta(hours=22),
                     handover_point="Library help desk"), ("bottle", 2, 22)),
        (priya, dict(item_name="Calculator", category="calculator", colour="grey",
                     description="Casio scientific calculator found under a bench in the lab corridor.",
                     location="ECE Department", found_at=now - timedelta(days=2, hours=4),
                     handover_point="Security Office"), ("calculator", 1, 31)),
        (rahul, dict(item_name="Black umbrella", category="umbrella", colour="black",
                     description="Folding black umbrella left at the bus stop.",
                     location="Bus Stop", found_at=now - timedelta(hours=6),
                     handover_point="Security Office"), ("umbrella", 0, 41)),
    ]

    created = []
    for owner, spec, photo in lost_specs:
        loc = _loc(spec.pop("location"))
        lost = LostItem(user_id=owner.id, location_id=loc.id if loc else None, **spec)
        if photo:
            lost.image_filename = save_demo_image(*photo)
        db.session.add(lost)
        db.session.flush()
        prepare_report(lost)
        create_or_update_alert(lost)
        created.append(lost)
    db.session.commit()

    for finder, spec, photo in found_specs:
        loc = _loc(spec.pop("location"))
        found = FoundItem(user_id=finder.id, location_id=loc.id if loc else None, **spec)
        if photo:
            found.image_filename = save_demo_image(*photo)
        db.session.add(found)
        db.session.flush()
        prepare_report(found)
        db.session.commit()
        matches = run_matching(found)   # new found report -> automatic matching
        if verbose:
            for m in matches:
                print(f"  Found '{found.item_name}' <-> Lost '{m.lost_item.item_name}': "
                      f"{m.score:.1f}% ({m.level})")
    if verbose:
        print("Demo data created.")
        print(f"  Students: aarav@college.edu, priya@college.edu, rahul@college.edu  (password: {DEMO_PASSWORD})")
        print(f"  Admin:    admin@college.edu  (password: {ADMIN_PASSWORD})")
    return admin
