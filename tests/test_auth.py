from conftest import ADMIN, Client


def test_first_run_redirects_to_setup(client):
    r = client.get("/")
    assert r.status_code == 302 and "/setup" in r.headers["Location"]
    assert client.get("/login").status_code == 302


def test_setup_validation(client):
    r = client.post("/setup", {"store_name": "", "full_name": "", "username": "a", "password": "123",
                               "password_confirm": "456", "currency_code": "1", "currency_symbol": ""})
    assert r.status_code == 200
    html = r.data.decode()
    assert "اسم المتجر مطلوب" in html and "كلمة المرور يجب ألا تقل" in html


def test_setup_only_once(admin, app):
    other = Client(app)
    r = other.post("/setup", {"store_name": "x", "full_name": "x", "username": "hacker",
                              "password": "Hack12345", "password_confirm": "Hack12345",
                              "currency_code": "USD", "currency_symbol": "$"})
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    assert other.login("hacker", "Hack12345").status_code == 200  # stays on login with error


def test_login_logout(admin, app):
    c = Client(app)
    assert c.get("/").status_code == 302
    r = c.login(ADMIN["username"], "wrong-pass1")
    assert "غير صحيحة" in r.data.decode()
    assert c.login(ADMIN["username"], ADMIN["password"]).status_code == 302
    assert c.get("/").status_code == 200
    c.logout()
    assert c.get("/").status_code == 302


def test_csrf_required(admin):
    r = admin.post("/customers/new", {"name": "x", "phone": "0501111111"}, csrf=False)
    assert r.status_code == 400


def test_login_rate_limit(admin, app):
    c = Client(app)
    for _ in range(5):
        c.login(ADMIN["username"], "bad-pass-1")
    r = c.login(ADMIN["username"], ADMIN["password"])
    assert r.status_code == 200 and "محاولات دخول فاشلة كثيرة" in r.data.decode()


def test_open_redirect_blocked(admin, app):
    c = Client(app)
    r = c.post("/login?next=//evil.com", {"username": ADMIN["username"], "password": ADMIN["password"]})
    assert r.headers["Location"] == "/"


def test_password_change_invalidates_other_sessions(admin, app):
    other = Client(app)
    other.login(ADMIN["username"], ADMIN["password"])
    assert other.get("/").status_code == 200
    r = admin.post("/account/password", {"current_password": ADMIN["password"], "new_password": "NewPass999",
                                         "new_password_confirm": "NewPass999"})
    assert r.status_code == 302
    assert admin.get("/").status_code == 200       # this session kept
    assert other.get("/").status_code == 302       # other session logged out


def test_security_headers(admin):
    r = admin.get("/")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"
