"""FindIT – AI-Powered Campus Lost and Found Recovery System.

Application factory: creates and configures the Flask app.
"""
import logging
import os

from flask import Flask, render_template

from config import Config

from .extensions import csrf, db, login_manager


def create_app(config_class=Config):
    app = Flask(__name__, instance_path=os.path.join(os.path.dirname(os.path.dirname(__file__)), "instance"))
    app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    _configure_ai(app)

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Blueprints (one per feature area)
    from .admin.routes import bp as admin_bp
    from .auth.routes import bp as auth_bp
    from .community.routes import bp as community_bp
    from .main.routes import bp as main_bp
    from .matches.routes import bp as matches_bp
    from .reports.routes import bp as reports_bp

    for bp in (main_bp, auth_bp, reports_bp, matches_bp, community_bp, admin_bp):
        app.register_blueprint(bp)

    _register_template_helpers(app)
    _register_error_handlers(app)

    from .cli import register_cli
    register_cli(app)

    with app.app_context():
        from .seed import ensure_database
        ensure_database()

    return app


def _configure_ai(app):
    """Create the shared AI encoders using the app configuration. Models are
    loaded lazily on first use, so the web server starts instantly."""
    from .ai import image_processing, ocr, text_processing
    enabled = not app.config["DISABLE_MODELS"]
    text_processing.set_text_encoder(text_processing.TextEncoder(app.config["TEXT_MODEL_NAME"], enabled=enabled))
    image_processing.set_image_encoder(image_processing.ImageEncoder(app.config["IMAGE_MODEL_NAME"], enabled=enabled))
    ocr.set_text_reader(ocr.TextReader(app.config["OCR_ENGINE"], enabled=enabled))


def _register_template_helpers(app):
    from flask_login import current_user

    from .models import CATEGORY_LABELS, MatchStatus, Status

    @app.context_processor
    def inject_globals():
        unread = 0
        if current_user.is_authenticated:
            unread = current_user.unread_notification_count()
        return {"unread_count": unread, "Status": Status, "MatchStatus": MatchStatus,
                "CATEGORY_LABELS": CATEGORY_LABELS}

    from .services.verification import can_see_found
    # templates ask "may this student see the found item?" before showing its photo or details
    app.jinja_env.globals["can_see_found"] = lambda found: can_see_found(found, current_user)

    @app.template_filter("dt")
    def format_datetime(value, fmt="%d %b %Y, %I:%M %p"):
        return value.strftime(fmt) if value else "—"

    @app.template_filter("pct")
    def format_pct(value):
        return "—" if value is None else f"{round(value * 100)}%"


def _register_error_handlers(app):
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, title="Access denied",
                               message="You do not have permission to view this page."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, title="Page not found",
                               message="The page or report you are looking for does not exist."), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("error.html", code=413, title="File too large",
                               message=f"Uploads must be smaller than {app.config['MAX_UPLOAD_MB']} MB."), 413

    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def csrf_error(e):
        return render_template("error.html", code=400, title="Session expired",
                               message="Your form session expired or was invalid. Please go back, refresh and try again."), 400
