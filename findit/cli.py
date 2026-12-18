"""Command-line helpers, run with ``flask <command>`` (or ``python manage.py``).

    flask init-db          create tables and default campus locations
    flask reset-db         DELETE everything and start again
    flask clear-reports    remove all reports so a demo starts from zero (keeps accounts)
    flask create-admin     create an administrator account
    flask seed-demo        add demo students and reports (with photos)
    flask download-models  download/cache the AI models in advance
    flask rematch          re-run the AI matching for all open reports
    flask security-check   refuse to go public while an admin uses a demo password
"""
import getpass

import click

from .extensions import db


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Create all tables and default campus locations."""
        from .seed import ensure_database
        ensure_database()
        click.echo("Database initialised.")

    @app.cli.command("reset-db")
    @click.confirmation_option(prompt="This deletes ALL data. Continue?")
    def reset_db():
        """Drop and recreate all tables."""
        from .seed import ensure_database
        db.drop_all()
        ensure_database()
        click.echo("Database reset.")

    @app.cli.command("clear-reports")
    @click.option("--students", is_flag=True, help="Also remove all student accounts (admins are kept).")
    @click.confirmation_option(prompt="This deletes ALL lost and found reports, matches, alerts and photos. Continue?")
    def clear_reports_cmd(students):
        """Start a demo from zero: remove every report, keep the accounts."""
        from .services.reset import clear_reports
        removed = clear_reports(remove_students=students)
        for label, count in removed.items():
            click.echo(f"  {label}: {count} removed")
        click.echo("Done. Every report count is now zero; admin accounts and campus locations are kept.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt="Admin e-mail")
    @click.option("--name", prompt="Admin name", default="Administrator")
    @click.option("--password", default=None, help="Leave empty to be prompted (recommended).")
    def create_admin(email, name, password):
        """Create (or promote) an administrator account."""
        from .models import User
        email = email.strip().lower()
        if not password:
            password = getpass.getpass("Password (min 8 chars, letters + numbers): ")
        if len(password) < 8 or not any(c.isdigit() for c in password) or not any(c.isalpha() for c in password):
            raise click.ClickException("Password must have at least 8 characters with letters and numbers.")
        user = User.query.filter_by(email=email).first()
        if user:
            user.role = "admin"
            user.set_password(password)
            click.echo(f"Existing user {email} promoted to admin.")
        else:
            user = User(name=name, email=email, role="admin")
            user.set_password(password)
            db.session.add(user)
            click.echo(f"Admin {email} created.")
        db.session.commit()

    @app.cli.command("seed-demo")
    def seed_demo_cmd():
        """Add demo users, reports and photos to try the matching engine."""
        from .demo_data import seed_demo
        seed_demo()

    @app.cli.command("download-models")
    def download_models():
        """Download and cache the pretrained AI models (needs internet once)."""
        from .ai import image_processing, text_processing
        t = text_processing.get_text_encoder()
        click.echo(f"Text model : {t.backend_label}" + (f"  [error: {t.load_error}]" if t.load_error else ""))
        i = image_processing.get_image_encoder()
        click.echo(f"Image model: {i.backend_label}" + (f"  [error: {i.load_error}]" if i.load_error else ""))
        from .ai import ocr
        r = ocr.get_text_reader()
        click.echo(f"Text reader: {r.backend_label}" + (f"  [error: {r.load_error}]" if r.load_error else ""))

    @app.cli.command("rematch")
    def rematch():
        """Re-run AI matching for every open report."""
        from .services.matching_service import rematch_all
        n = rematch_all()
        click.echo(f"Matching finished: {n} match records created/updated.")

    @app.cli.command("security-check")
    def security_check():
        """Before sharing FindIT on the internet: an admin must not use the demo
        password (it is printed in the README). Students still on the demo
        password are only listed."""
        from .demo_data import ADMIN_PASSWORD, DEMO_PASSWORD
        from .models import User
        bad_admins, demo_students = [], []
        for user in User.query.all():
            if user.is_admin and user.check_password(ADMIN_PASSWORD):
                bad_admins.append(user.email)
            elif not user.is_admin and user.check_password(DEMO_PASSWORD):
                demo_students.append(user.email)
        if demo_students:
            click.echo("Note: these demo students use the public demo password: " + ", ".join(demo_students))
        if bad_admins:
            raise click.ClickException(
                "These admins still use the demo password, so anyone could open the admin panel: "
                + ", ".join(bad_admins) + "\nChange it first:  flask create-admin --email " + bad_admins[0])
        click.echo("Security check passed: no admin uses the demo password.")

