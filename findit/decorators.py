"""Role-based access control helpers."""
from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def admin_required(view):
    """Only logged-in admins may open the view (others get 403 Forbidden)."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def student_required(view):
    """Student-only pages (admins use the admin panel instead)."""
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped
