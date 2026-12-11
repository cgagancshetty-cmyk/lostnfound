"""Admin-editable settings (matching weights and thresholds).

Defaults come from config.py; changes made on the admin Settings page are
saved in the ``system_settings`` table and override the defaults.
"""
import json

from flask import current_app

from ..ai.matching_engine import COMPONENTS, MatchConfig
from ..extensions import db
from ..models import SystemSetting


def _defaults():
    cfg = current_app.config
    return {
        "weights": dict(cfg["MATCH_WEIGHTS"]),
        "high_threshold": cfg["MATCH_HIGH_THRESHOLD"],
        "possible_threshold": cfg["MATCH_POSSIBLE_THRESHOLD"],
        "store_threshold": cfg["MATCH_STORE_THRESHOLD"],
        "duplicate_threshold": cfg["DUPLICATE_THRESHOLD"],
        "location_max_distance_m": cfg["LOCATION_MAX_DISTANCE_M"],
        "time_window_days": cfg["TIME_WINDOW_DAYS"],
    }


def get_settings():
    settings = _defaults()
    for row in SystemSetting.query.all():
        try:
            value = json.loads(row.value_json)
        except ValueError:
            continue
        if row.key == "weights" and isinstance(value, dict):
            settings["weights"].update({k: float(v) for k, v in value.items() if k in COMPONENTS})
        elif row.key in settings:
            settings[row.key] = value
    return settings


def save_settings(new_values):
    for key, value in new_values.items():
        row = db.session.get(SystemSetting, key)
        if row is None:
            row = SystemSetting(key=key, value_json=json.dumps(value))
            db.session.add(row)
        else:
            row.value_json = json.dumps(value)
    db.session.commit()


def match_config(settings=None):
    s = settings or get_settings()
    return MatchConfig(
        weights=s["weights"],
        high_threshold=float(s["high_threshold"]),
        possible_threshold=float(s["possible_threshold"]),
        location_max_distance_m=float(s["location_max_distance_m"]),
        time_window_days=float(s["time_window_days"]),
    )
