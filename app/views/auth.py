from datetime import datetime, timedelta

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import get_db, now_iso, query_one, query_value, transaction
from ..security import safe_next_url
from ..settings_store import save_settings
from ..utils import normalize_digits

bp = Blueprint("auth", __name__)

MAX_ATTEMPTS = 5
LOCK_MINUTES = 15
MIN_PASSWORD = 8
# Dummy hash so a login for an unknown user costs the same time as a real one.
_DUMMY_HASH = generate_password_hash("timing-equaliser-not-a-password")


def validate_password(pw: str, confirm: str | None = None) -> str | None:
    if len(pw) < MIN_PASSWORD:
        return f"كلمة المرور يجب ألا تقل عن {MIN_PASSWORD} أحرف"
    if pw.isdigit() or pw.isalpha():
        return "كلمة المرور يجب أن تحتوي على أحرف وأرقام معاً"
    if confirm is not None and pw != confirm:
        return "كلمتا المرور غير متطابقتين"
    return None


def validate_username(username: str) -> str | None:
    if not (3 <= len(username) <= 32) or not all(c.isalnum() or c in "._-" for c in username):
        return "اسم المستخدم من 3 إلى 32 حرفاً (حروف وأرقام و . _ - فقط)"
    return None


def _client_ip():
    return request.remote_addr or "unknown"


def _start_session(user):
    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["session_version"] = user["session_version"]


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    if query_value("SELECT COUNT(*) FROM users", default=0) > 0:
        return redirect(url_for("auth.login"))
    errors, form = {}, request.form
    if request.method == "POST":
        full_name = form.get("full_name", "").strip()
        username = form.get("username", "").strip()
        password = form.get("password", "")
        store_name = form.get("store_name", "").strip()
        currency_code = form.get("currency_code", "").strip().upper()
        currency_symbol = form.get("currency_symbol", "").strip()
        decimals = normalize_digits(form.get("currency_decimals", "2"))
        if not store_name:
            errors["store_name"] = "اسم المتجر مطلوب"
        if not full_name:
            errors["full_name"] = "الاسم الكامل مطلوب"
        if e := validate_username(username):
            errors["username"] = e
        if e := validate_password(password, form.get("password_confirm", "")):
            errors["password"] = e
        if not (len(currency_code) == 3 and currency_code.isalpha()):
            errors["currency_code"] = "رمز العملة 3 أحرف لاتينية مثل SAR أو YER"
        if not currency_symbol or len(currency_symbol) > 8:
            errors["currency_symbol"] = "رمز العرض مطلوب (حتى 8 أحرف)"
        if decimals not in ("0", "1", "2", "3"):
            errors["currency_decimals"] = "عدد المنازل العشرية من 0 إلى 3"
        if not errors:
            with transaction() as conn:
                # Re-check inside the transaction to avoid a race creating two admins.
                if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                    conn.execute(
                        "INSERT INTO users(username, full_name, password_hash, role, created_at) "
                        "VALUES (?, ?, ?, 'admin', ?)",
                        (username, full_name, generate_password_hash(password), now_iso()),
                    )
                    save_settings(conn, {
                        "store_name": store_name,
                        "currency_code": currency_code,
                        "currency_symbol": currency_symbol,
                        "currency_decimals": decimals,
                    })
            user = query_one("SELECT * FROM users WHERE username = ?", (username,))
            _start_session(user)
            flash("تم إنشاء حساب المدير بنجاح. مرحباً بك!", "success")
            return redirect(url_for("dashboard.index"))
    return render_template("auth/setup.html", errors=errors, form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("dashboard.index"))
    if query_value("SELECT COUNT(*) FROM users", default=0) == 0:
        return redirect(url_for("auth.setup"))
    error = None
    username = ""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        ip = _client_ip()
        since = (datetime.now() - timedelta(minutes=LOCK_MINUTES)).replace(microsecond=0).isoformat(sep=" ")
        recent = query_value(
            "SELECT COUNT(*) FROM login_attempts WHERE attempted_at >= ? AND (username = ? COLLATE NOCASE OR ip = ?)",
            (since, username, ip), default=0,
        )
        if recent >= MAX_ATTEMPTS:
            error = f"محاولات دخول فاشلة كثيرة. حاول مرة أخرى بعد {LOCK_MINUTES} دقيقة."
        else:
            user = query_one("SELECT * FROM users WHERE username = ?", (username,))
            ok = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
            if user and ok and user["is_active"]:
                with transaction() as conn:
                    conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now_iso(), user["id"]))
                    conn.execute(
                        "DELETE FROM login_attempts WHERE username = ? COLLATE NOCASE AND ip = ?", (username, ip)
                    )
                _start_session(user)
                target = safe_next_url(request.args.get("next")) or url_for("dashboard.index")
                return redirect(target)
            with transaction() as conn:
                conn.execute(
                    "INSERT INTO login_attempts(username, ip, attempted_at) VALUES (?, ?, ?)",
                    (username, ip, now_iso()),
                )
                conn.execute("DELETE FROM login_attempts WHERE attempted_at < ?", (since,))
            if user and ok and not user["is_active"]:
                error = "هذا الحساب موقوف. تواصل مع مدير النظام."
            else:
                error = "اسم المستخدم أو كلمة المرور غير صحيحة."
    return render_template("auth/login.html", error=error, username=username)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("تم تسجيل الخروج.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/account/password", methods=["GET", "POST"])
def change_password():
    errors = {}
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        if not check_password_hash(g.user["password_hash"], current):
            errors["current_password"] = "كلمة المرور الحالية غير صحيحة"
        elif e := validate_password(new, request.form.get("new_password_confirm", "")):
            errors["new_password"] = e
        if not errors:
            with transaction() as conn:
                conn.execute(
                    "UPDATE users SET password_hash = ?, session_version = session_version + 1 WHERE id = ?",
                    (generate_password_hash(new), g.user["id"]),
                )
            user = get_db().execute("SELECT * FROM users WHERE id = ?", (g.user["id"],)).fetchone()
            _start_session(user)  # keep this session, invalidate all others
            flash("تم تغيير كلمة المرور. تم تسجيل الخروج من الأجهزة الأخرى.", "success")
            return redirect(url_for("dashboard.index"))
    return render_template("auth/password.html", errors=errors)
