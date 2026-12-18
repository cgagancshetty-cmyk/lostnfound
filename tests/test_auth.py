"""Registration, login and access control (AUTH-1 … AUTH-6, spec tests 1 and 11)."""
from findit.models import User
from tests.conftest import login, logout, make_user


def test_register_and_login(client):
    r = client.post("/register", data={"name": "Asha Rao", "email": "Asha@College.edu", "student_id": "23CS001",
                                       "password": "secret123", "confirm": "secret123"}, follow_redirects=True)
    assert b"Account created" in r.data
    user = User.query.filter_by(email="asha@college.edu").first()
    assert user is not None and user.role == "student"
    assert user.password_hash != "secret123" and user.check_password("secret123")      # AUTH-2
    r = login(client, "asha@college.edu", "secret123")
    assert b"Welcome back" in r.data and b"Hi, Asha" in r.data


def test_register_rejects_duplicate_email_and_weak_password(client):
    make_user("taken@college.edu")
    r = client.post("/register", data={"name": "X Y", "email": "taken@college.edu",
                                       "password": "secret123", "confirm": "secret123"})
    assert b"already exists" in r.data
    r = client.post("/register", data={"name": "X Y", "email": "new@college.edu",
                                       "password": "short", "confirm": "short"})
    assert b"at least 8 characters" in r.data
    assert User.query.count() == 1


def test_register_enforces_email_domain(app, client):
    app.config["ALLOWED_EMAIL_DOMAIN"] = "college.edu"
    r = client.post("/register", data={"name": "X Y", "email": "x@gmail.com",
                                       "password": "secret123", "confirm": "secret123"})
    assert b"@college.edu" in r.data
    assert User.query.count() == 0


def test_wrong_password_rejected(client):
    make_user("s@college.edu")
    r = login(client, "s@college.edu", "WrongPass1")
    assert b"Incorrect e-mail or password" in r.data


def test_disabled_account_cannot_log_in(client, db):
    user = make_user("s@college.edu")
    user.is_enabled = False
    db.session.commit()
    assert b"has been disabled" in login(client, "s@college.edu").data


def test_student_cannot_use_admin_login(client):
    make_user("s@college.edu")
    assert b"administrators only" in login(client, "s@college.edu", admin=True).data


def test_admin_pages_forbidden_for_students(client):
    make_user("s@college.edu")
    login(client, "s@college.edu")
    for url in ["/admin/", "/admin/reports", "/admin/users", "/admin/matches", "/admin/locations", "/admin/settings"]:
        assert client.get(url).status_code == 403, url
    assert client.post("/admin/rematch").status_code == 403


def test_admin_pages_require_login(client):
    r = client.get("/admin/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_admin_can_open_admin_pages(client):
    make_user("admin@college.edu", role="admin")
    login(client, "admin@college.edu", admin=True)
    for url in ["/admin/", "/admin/reports", "/admin/reports?kind=found", "/admin/users", "/admin/matches",
                "/admin/locations", "/admin/settings"]:
        assert client.get(url).status_code == 200, url
    # admins use the admin panel, not the student pages
    assert client.get("/lost/new").status_code == 403


def test_logout_requires_post_and_logs_out(client):
    make_user("s@college.edu")
    login(client, "s@college.edu")
    assert client.get("/logout").status_code == 405
    logout(client)
    assert client.get("/dashboard").status_code == 302


def test_open_redirect_blocked(client):
    make_user("s@college.edu")
    r = client.post("/login?next=//evil.example.com", data={"email": "s@college.edu", "password": "Password1"})
    assert "evil.example.com" not in r.headers["Location"]


def test_csrf_enforced_when_enabled(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    make_user("s@college.edu")
    r = client.post("/login", data={"email": "s@college.edu", "password": "Password1"})
    assert r.status_code == 400 and b"Session expired" in r.data


def test_cli_create_admin(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["create-admin", "--email", "boss@college.edu", "--name", "Boss",
                                 "--password", "Admin12345"])
    assert result.exit_code == 0, result.output
    assert User.query.filter_by(email="boss@college.edu").first().is_admin
    weak = runner.invoke(args=["create-admin", "--email", "b2@college.edu", "--name", "B", "--password", "weak"])
    assert weak.exit_code != 0


def test_cli_security_check_blocks_demo_admin_password(app):
    """Going public (run_windows_public.bat) stops while an admin uses the demo password."""
    runner = app.test_cli_runner()
    runner.invoke(args=["create-admin", "--email", "boss@college.edu", "--name", "Boss", "--password", "Admin12345"])
    blocked = runner.invoke(args=["security-check"])
    assert blocked.exit_code != 0 and "boss@college.edu" in blocked.output
    runner.invoke(args=["create-admin", "--email", "boss@college.edu", "--name", "Boss", "--password", "Better2026x"])
    ok = runner.invoke(args=["security-check"])
    assert ok.exit_code == 0 and "passed" in ok.output
