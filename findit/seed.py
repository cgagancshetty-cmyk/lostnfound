"""Database initialisation and default data.

``ensure_database()`` runs at start-up: it creates missing tables and adds
a default list of campus locations the first time. (For a student project
this is simpler and more reliable than a migration framework. If you change
a model, delete instance/findit.db and run ``flask init-db`` again.)
"""
from .extensions import db
from .models import CampusLocation

# (name, zone, x metres, y metres, description) — a simple imaginary campus grid.
DEFAULT_LOCATIONS = [
    ("Main Gate", "Entrance", 0, 0, "Security cabin at the main entrance"),
    ("Security Office", "Entrance", 40, 20, "Lost items are often handed in here"),
    ("Admin Block", "Academic", 120, 80, "Offices, accounts section"),
    ("Central Library", "Academic", 200, 150, "Reading halls and book bank"),
    ("CSE Department", "Academic", 260, 120, "Labs and classrooms"),
    ("ECE Department", "Academic", 300, 180, "Labs and classrooms"),
    ("Mechanical Workshop", "Academic", 380, 90, "Workshop and drawing hall"),
    ("Seminar Hall", "Academic", 230, 210, "Main auditorium"),
    ("Canteen", "Student Life", 180, 280, "Main food court"),
    ("Juice Corner", "Student Life", 220, 300, "Snacks near the canteen"),
    ("Sports Ground", "Sports", 450, 350, "Cricket and football ground"),
    ("Indoor Stadium", "Sports", 500, 300, "Badminton and table tennis"),
    ("Gym", "Sports", 520, 260, "College gymnasium"),
    ("Boys Hostel", "Hostel", 650, 420, "Hostel blocks A–C"),
    ("Girls Hostel", "Hostel", 620, 100, "Hostel blocks D–E"),
    ("Parking Area", "Entrance", 60, 120, "Two-wheeler and car parking"),
    ("Bus Stop", "Entrance", -40, 30, "College bus pick-up point"),
]


# Columns added after the first release: (table, column, SQL type).
# create_all() never changes existing tables, so older databases get them here.
ADDED_COLUMNS = [
    ("lost_items", "ocr_text", "TEXT"),
    ("found_items", "ocr_text", "TEXT"),
    ("matches", "ocr_score", "FLOAT"),
    ("matches", "claim_check", "VARCHAR(20)"),
    ("found_items", "finder_note", "TEXT"),
    ("found_items", "visual_details_json", "TEXT"),
    ("found_items", "blurred_filename", "VARCHAR(120)"),
    ("matches", "handover_code", "VARCHAR(4)"),
    ("matches", "handover_attempts", "INTEGER NOT NULL DEFAULT 0"),
    ("matches", "handed_over_at", "DATETIME"),
    ("matches", "handed_over_by_id", "INTEGER REFERENCES users(id)"),
]


def _add_missing_columns():
    inspector = db.inspect(db.engine)
    for table, column, sql_type in ADDED_COLUMNS:
        existing = {c["name"] for c in inspector.get_columns(table)}
        if column not in existing:
            db.session.execute(db.text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))
    db.session.commit()


def ensure_database():
    db.create_all()
    _add_missing_columns()
    if CampusLocation.query.count() == 0:
        for name, zone, x, y, desc in DEFAULT_LOCATIONS:
            db.session.add(CampusLocation(name=name, zone=zone, map_x=x, map_y=y, description=desc))
        db.session.commit()
