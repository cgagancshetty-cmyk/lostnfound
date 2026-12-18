"""Database initialisation and default data.

``ensure_database()`` runs at start-up: it creates missing tables and adds
a default list of campus locations the first time. (For a student project
this is simpler and more reliable than a migration framework. If you change
a model, delete instance/findit.db and run ``flask init-db`` again.)
"""
from .extensions import db
from .models import CampusLocation

# (name, zone, description). Places in the same zone count as nearby when matching.
DEFAULT_LOCATIONS = [
    ("Main Gate", "Entrance", "Security cabin at the main entrance"),
    ("Security Office", "Entrance", "Lost items are often handed in here"),
    ("Admin Block", "Academic", "Offices, accounts section"),
    ("Central Library", "Academic", "Reading halls and book bank"),
    ("CSE Department", "Academic", "Labs and classrooms"),
    ("ECE Department", "Academic", "Labs and classrooms"),
    ("Mechanical Workshop", "Academic", "Workshop and drawing hall"),
    ("Seminar Hall", "Academic", "Main auditorium"),
    ("Canteen", "Student Life", "Main food court"),
    ("Juice Corner", "Student Life", "Snacks near the canteen"),
    ("Sports Ground", "Sports", "Cricket and football ground"),
    ("Indoor Stadium", "Sports", "Badminton and table tennis"),
    ("Gym", "Sports", "College gymnasium"),
    ("Boys Hostel", "Hostel", "Hostel blocks A–C"),
    ("Girls Hostel", "Hostel", "Hostel blocks D–E"),
    ("Parking Area", "Entrance", "Two-wheeler and car parking"),
    ("Bus Stop", "Entrance", "College bus pick-up point"),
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


# Columns removed later. SQLite 3.35+ can drop them; the old NOT NULL map_x/map_y
# columns would otherwise make adding a new campus location fail.
REMOVED_COLUMNS = [
    ("campus_locations", "map_x"),
    ("campus_locations", "map_y"),
]


def _add_missing_columns():
    inspector = db.inspect(db.engine)
    for table, column, sql_type in ADDED_COLUMNS:
        existing = {c["name"] for c in inspector.get_columns(table)}
        if column not in existing:
            db.session.execute(db.text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))
    for table, column in REMOVED_COLUMNS:
        existing = {c["name"] for c in inspector.get_columns(table)}
        if column in existing:
            try:
                db.session.execute(db.text(f"ALTER TABLE {table} DROP COLUMN {column}"))
                db.session.commit()
            except Exception as exc:       # SQLite older than 3.35: keep the column, app still runs
                db.session.rollback()
                print(f"Note: could not remove old column {table}.{column} ({exc}). "
                      "Reset the database if adding a campus location fails.")
    db.session.commit()


def ensure_database():
    db.create_all()
    _add_missing_columns()
    if CampusLocation.query.count() == 0:
        for name, zone, desc in DEFAULT_LOCATIONS:
            db.session.add(CampusLocation(name=name, zone=zone, description=desc))
        db.session.commit()
