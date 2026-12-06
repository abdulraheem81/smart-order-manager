"""Typed access to the key/value settings table."""
import json

from flask import g

from .db import get_db
from .permissions import DEFAULT_EMPLOYEE_PERMISSIONS

DEFAULTS = {
    "store_name": "",
    "store_phone": "",
    "store_address": "",
    "currency_code": "YER",
    "currency_symbol": "ر.ي",
    "currency_decimals": "0",
    "tax_enabled": "0",
    "tax_rate": "0",          # percent * 100
    "tax_label": "الضريبة",
    "order_prefix": "ORD",
    "employee_permissions": json.dumps(DEFAULT_EMPLOYEE_PERMISSIONS),
}


class Settings:
    def __init__(self, raw: dict):
        self.raw = {**DEFAULTS, **raw}

    def __getitem__(self, key):
        return self.raw[key]

    @property
    def store_name(self):
        return self.raw["store_name"] or "Smart Order Manager"

    @property
    def currency_symbol(self):
        return self.raw["currency_symbol"]

    @property
    def currency_code(self):
        return self.raw["currency_code"]

    @property
    def currency_decimals(self) -> int:
        try:
            return max(0, min(3, int(self.raw["currency_decimals"])))
        except ValueError:
            return 2

    @property
    def tax_enabled(self) -> bool:
        return self.raw["tax_enabled"] == "1"

    @property
    def tax_rate(self) -> int:
        try:
            return int(self.raw["tax_rate"])
        except ValueError:
            return 0

    @property
    def tax_label(self):
        return self.raw["tax_label"] or "الضريبة"

    @property
    def order_prefix(self):
        return self.raw["order_prefix"] or "ORD"

    @property
    def employee_permissions(self) -> list:
        try:
            value = json.loads(self.raw["employee_permissions"])
            return value if isinstance(value, list) else []
        except (ValueError, TypeError):
            return list(DEFAULT_EMPLOYEE_PERMISSIONS)


def load_settings() -> Settings:
    if "settings" not in g:
        rows = get_db().execute("SELECT key, value FROM settings").fetchall()
        g.settings = Settings({r["key"]: r["value"] for r in rows})
    return g.settings


def save_settings(conn, values: dict):
    for key, value in values.items():
        if key not in DEFAULTS:
            raise KeyError(key)
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
    g.pop("settings", None)
