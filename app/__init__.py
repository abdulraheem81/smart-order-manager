"""Smart Order Manager — Flask application factory."""
import logging
import os
import secrets
from datetime import timedelta

from flask import Flask, g, render_template, request
from werkzeug.exceptions import HTTPException

from . import db
from .orders_logic import STATUS_LABELS, STATUS_COLORS
from .permissions import ROLES
from .security import before_request, csrf_token, has_perm, set_security_headers
from .settings_store import load_settings
from .utils import format_money, format_percent, format_qty


def _secret_key(data_dir: str) -> str:
    env = os.environ.get("SOM_SECRET_KEY")
    if env:
        return env
    # Stored next to the database so it survives container redeploys.
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, "secret_key")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    key = secrets.token_hex(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.update(
        DATABASE=os.environ.get("SOM_DATABASE", os.path.join(app.instance_path, "smart_orders.db")),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SOM_SECURE_COOKIES", "0") == "1",
        SESSION_COOKIE_NAME="som_session",
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _secret_key(os.path.dirname(os.path.abspath(app.config["DATABASE"])))

    if os.environ.get("SOM_TRUST_PROXY", "0") == "1":
        # Behind one reverse proxy (Coolify/Traefik, Nginx): use the real client IP
        # and scheme from X-Forwarded-* headers (needed for login rate limiting).
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_db(app)

    from .views import auth, customers, dashboard, orders, reports, settings, users

    for module in (auth, dashboard, customers, orders, reports, users, settings):
        app.register_blueprint(module.bp)

    @app.get("/healthz")
    def healthz():
        db.query_value("SELECT 1")
        return {"status": "ok"}

    app.before_request(before_request)
    app.after_request(set_security_headers)

    @app.context_processor
    def inject_globals():
        s = load_settings()
        return {
            "csrf_token": csrf_token,
            "can": has_perm,
            "settings": s,
            "current_user": g.get("user"),
            "STATUS_LABELS": STATUS_LABELS,
            "STATUS_COLORS": STATUS_COLORS,
            "ROLES": ROLES,
            "nav_late_count": lambda: db.query_value(
                "SELECT COUNT(*) FROM orders WHERE status IN ('new','confirmed','in_progress','ready') "
                "AND delivery_date IS NOT NULL AND delivery_date < date('now','localtime')", default=0),
            "order_symbol":lambda o: s.currency_symbol if o["currency"] == s.currency_code else o["currency"],
        }

    @app.template_filter("money")
    def money_filter(value, symbol=None):
        s = load_settings()
        return format_money(value or 0, s.currency_decimals, s.currency_symbol if symbol is None else symbol)

    @app.template_filter("qty")
    def qty_filter(value):
        return format_qty(value or 0)

    @app.template_filter("percent")
    def percent_filter(value):
        return format_percent(value or 0)

    @app.template_filter("dt")
    def dt_filter(value):
        return (value or "")[:16]

    @app.errorhandler(HTTPException)
    def handle_http_error(err):
        messages = {
            400: "طلب غير صالح",
            401: "يجب تسجيل الدخول",
            403: "ليست لديك صلاحية للوصول إلى هذه الصفحة",
            404: "الصفحة أو السجل المطلوب غير موجود",
            405: "طريقة الطلب غير مسموحة",
            409: "تغيّرت حالة السجل أثناء الحفظ. أعد فتح الصفحة وحاول مرة أخرى",
            413: "حجم البيانات المرسلة كبير جداً",
        }
        title = messages.get(err.code, "حدث خطأ")
        detail = err.description if err.code == 400 else None
        return render_template("error.html", code=err.code, title=title, detail=detail), err.code

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        app.logger.exception("Unhandled error on %s %s", request.method, request.path)
        return render_template("error.html", code=500, title="حدث خطأ غير متوقع في الخادم",
                               detail="تم تسجيل الخطأ. حاول مرة أخرى، وإن تكرر فتواصل مع الدعم الفني."), 500

    logging.basicConfig(level=logging.INFO)
    return app
