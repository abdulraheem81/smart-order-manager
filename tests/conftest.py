import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402


@pytest.fixture
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "DATABASE": str(tmp_path / "test.db"),
    })


class Client:
    """Test client wrapper that transparently includes the CSRF token."""

    def __init__(self, app):
        self.c = app.test_client()

    def token(self):
        with self.c.session_transaction() as s:
            s.setdefault("_csrf", "tok-" + os.urandom(8).hex())
            return s["_csrf"]

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, data=None, csrf=True, **kw):
        data = dict(data or {}) if not isinstance(data, list) else data
        if csrf:
            if isinstance(data, list):
                data = data + [("_csrf", self.token())]
            else:
                data["_csrf"] = self.token()
        if isinstance(data, list):
            from werkzeug.datastructures import MultiDict
            data = MultiDict(data)
        return self.c.post(url, data=data, **kw)

    def login(self, username, password):
        return self.post("/login", {"username": username, "password": password})

    def logout(self):
        return self.post("/logout")


ADMIN = {"username": "admin", "password": "Admin12345"}


@pytest.fixture
def client(app):
    return Client(app)


@pytest.fixture
def admin(app):
    c = Client(app)
    r = c.post("/setup", {
        "store_name": "متجر الاختبار", "currency_code": "SAR", "currency_symbol": "ر.س",
        "currency_decimals": "2", "full_name": "المدير", "username": ADMIN["username"],
        "password": ADMIN["password"], "password_confirm": ADMIN["password"],
    })
    assert r.status_code == 302, r.data.decode()
    return c


@pytest.fixture
def employee(app, admin):
    r = admin.post("/users/new", {"full_name": "موظف", "username": "emp", "role": "employee",
                                  "password": "Emp123456", "password_confirm": "Emp123456"})
    assert r.status_code == 302
    c = Client(app)
    assert c.login("emp", "Emp123456").status_code == 302
    return c


def make_customer(c, name="أحمد علي", phone="0501234567", **extra):
    r = c.post("/customers/new", {"name": name, "phone": phone, **extra})
    assert r.status_code == 302, r.data.decode()
    return int(r.headers["Location"].rstrip("/").split("/")[-1])


def order_form(customer_id, items, **extra):
    data = [("customer_id", str(customer_id)), ("order_date", extra.pop("order_date", "2026-12-01"))]
    for desc, qty, price in items:
        data += [("item_description", desc), ("item_quantity", qty), ("item_price", price)]
    for k, v in extra.items():
        data.append((k, v))
    return data


def make_order(c, customer_id, items=(("منتج", "2", "10"),), **extra):
    r = c.post("/orders/new", order_form(customer_id, list(items), **extra))
    assert r.status_code == 302, r.data.decode()
    return int(r.headers["Location"].rstrip("/").split("/")[-1])
