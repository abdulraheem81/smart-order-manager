import sqlite3

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from ..db import now_iso, query_all, query_one, query_value, transaction
from ..permissions import ROLES
from ..security import permission_required
from .auth import validate_password, validate_username

bp = Blueprint("users", __name__, url_prefix="/users")


def _active_admins_except(user_id):
    return query_value(
        "SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1 AND id != ?", (user_id,), default=0)


@bp.route("/")
@permission_required("users.manage")
def index():
    users = query_all("SELECT * FROM users ORDER BY is_active DESC, role, full_name")
    return render_template("users/index.html", users=users)


@bp.route("/new", methods=["GET", "POST"])
@permission_required("users.manage")
def create():
    errors = {}
    form = request.form
    if request.method == "POST":
        full_name = form.get("full_name", "").strip()
        username = form.get("username", "").strip()
        role = form.get("role", "")
        password = form.get("password", "")
        if not full_name or len(full_name) > 100:
            errors["full_name"] = "الاسم الكامل مطلوب (حتى 100 حرف)"
        if e := validate_username(username):
            errors["username"] = e
        elif query_one("SELECT 1 FROM users WHERE username = ?", (username,)):
            errors["username"] = "اسم المستخدم مستخدم مسبقاً"
        if role not in ROLES:
            errors["role"] = "اختر الدور"
        if e := validate_password(password, form.get("password_confirm", "")):
            errors["password"] = e
        if not errors:
            try:
                with transaction() as conn:
                    conn.execute(
                        "INSERT INTO users(username, full_name, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                        (username, full_name, generate_password_hash(password), role, now_iso()))
            except sqlite3.IntegrityError:
                errors["username"] = "اسم المستخدم مستخدم مسبقاً"
            else:
                flash(f"تم إنشاء حساب {full_name}.", "success")
                return redirect(url_for("users.index"))
    return render_template("users/form.html", user=None, form=form, errors=errors)


@bp.route("/<int:user_id>/edit", methods=["GET", "POST"])
@permission_required("users.manage")
def edit(user_id):
    user = query_one("SELECT * FROM users WHERE id = ?", (user_id,))
    if user is None:
        abort(404)
    errors = {}
    form = request.form if request.method == "POST" else {
        "full_name": user["full_name"], "role": user["role"], "is_active": "1" if user["is_active"] else ""}
    if request.method == "POST":
        full_name = form.get("full_name", "").strip()
        role = form.get("role", "")
        is_active = form.get("is_active") == "1"
        password = form.get("password", "")
        if not full_name or len(full_name) > 100:
            errors["full_name"] = "الاسم الكامل مطلوب (حتى 100 حرف)"
        if role not in ROLES:
            errors["role"] = "اختر الدور"
        if user_id == g.user["id"] and (role != "admin" or not is_active):
            errors["role"] = "لا يمكنك إيقاف حسابك أو إزالة صلاحية المدير عن نفسك"
        elif user["role"] == "admin" and (role != "admin" or not is_active) and _active_admins_except(user_id) == 0:
            errors["role"] = "يجب أن يبقى مدير نشط واحد على الأقل"
        if password and user_id == g.user["id"]:
            errors["password"] = "لتغيير كلمة مرورك استخدم صفحة «تغيير كلمة المرور»"
        elif password and (e := validate_password(password, form.get("password_confirm", ""))):
            errors["password"] = e
        if not errors:
            with transaction() as conn:
                # Any change to role/status/password logs the user out everywhere.
                bump = (role != user["role"]) or (is_active != bool(user["is_active"])) or bool(password)
                conn.execute(
                    "UPDATE users SET full_name = ?, role = ?, is_active = ?, "
                    "session_version = session_version + ? WHERE id = ?",
                    (full_name, role, int(is_active), 1 if bump else 0, user_id))
                if password:
                    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                                 (generate_password_hash(password), user_id))
            flash("تم حفظ بيانات المستخدم.", "success")
            return redirect(url_for("users.index"))
    return render_template("users/form.html", user=user, form=form, errors=errors)
