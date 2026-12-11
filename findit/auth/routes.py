"""Registration, login (student + admin) and logout."""
from urllib.parse import urlsplit

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..forms import LoginForm, RegistrationForm
from ..models import User, local_now
from ..services.notifications import log_activity

bp = Blueprint("auth", __name__)


def _safe_next(default):
    """Only follow relative 'next' URLs (prevents open-redirect attacks)."""
    target = request.args.get("next", "")
    if target and not urlsplit(target).netloc and target.startswith("/"):
        return target
    return default


def _home_for(user):
    return url_for("admin.dashboard") if user.is_admin else url_for("main.dashboard")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(_home_for(current_user))
    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(name=form.name.data.strip(), email=form.email.data.strip().lower(),
                    student_id=(form.student_id.data or "").strip() or None, role="student")
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.flush()
        log_activity("user_registered", user.name, user.id)
        db.session.commit()
        flash("Account created. You can log in now.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/register.html", form=form)


def _login(form, admin_only):
    user = User.query.filter_by(email=form.email.data.strip().lower()).first()
    if user is None or not user.check_password(form.password.data):
        flash("Incorrect e-mail or password.", "danger")
        return None
    if not user.is_enabled:
        flash("This account has been disabled. Please contact the administrator.", "danger")
        return None
    if admin_only and not user.is_admin:
        flash("This login is for administrators only.", "danger")
        return None
    login_user(user, remember=form.remember.data)
    user.last_login_at = local_now()
    db.session.commit()
    return user


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(_home_for(current_user))
    form = LoginForm()
    if form.validate_on_submit():
        user = _login(form, admin_only=False)
        if user:
            flash(f"Welcome back, {user.name.split()[0]}!", "success")
            return redirect(_safe_next(_home_for(user)))
    return render_template("auth/login.html", form=form, admin=False)


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if current_user.is_authenticated and current_user.is_admin:
        return redirect(url_for("admin.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = _login(form, admin_only=True)
        if user:
            return redirect(_safe_next(url_for("admin.dashboard")))
    return render_template("auth/login.html", form=form, admin=True)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.index"))
