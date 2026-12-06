import sqlite3

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from ..db import now_iso, query_all, query_one, query_value, transaction
from ..orders_logic import ORDER_LIST_SQL
from ..security import permission_required
from ..utils import EMAIL_RE, PHONE_RE, clean_phone
from .common import paginate

bp = Blueprint("customers", __name__, url_prefix="/customers")

FIELDS = ("name", "phone", "email", "city", "address", "notes")
LIMITS = {"name": 120, "email": 160, "city": 80, "address": 300, "notes": 1000}


def _validate(form, exclude_id=None):
    data = {f: (form.get(f) or "").strip() for f in FIELDS}
    data["phone"] = clean_phone(data["phone"])
    data["email"] = data["email"].lower()
    errors = {}
    if not data["name"]:
        errors["name"] = "اسم العميل مطلوب"
    if not data["phone"]:
        errors["phone"] = "رقم الهاتف مطلوب"
    elif not PHONE_RE.match(data["phone"]):
        errors["phone"] = "رقم الهاتف غير صالح (7 إلى 15 رقماً، ويمكن أن يبدأ بـ +)"
    else:
        dup = query_one("SELECT id, name FROM customers WHERE phone = ? AND id IS NOT ?",
                        (data["phone"], exclude_id))
        if dup:
            errors["phone"] = f"رقم الهاتف مسجل مسبقاً للعميل: {dup['name']}"
    if data["email"] and not EMAIL_RE.match(data["email"]):
        errors["email"] = "البريد الإلكتروني غير صالح"
    for f, limit in LIMITS.items():
        if len(data[f]) > limit:
            errors[f] = f"النص طويل جداً (الحد {limit} حرفاً)"
    return data, errors


def _get_or_404(customer_id):
    row = query_one("SELECT * FROM customers WHERE id = ?", (customer_id,))
    if row is None:
        abort(404)
    return row


@bp.route("/")
@permission_required("customers.view")
def index():
    q = (request.args.get("q") or "").strip()[:100]
    where, params = "", []
    if q:
        like = f"%{q.replace('%', '').replace('_', '')}%"
        phone_q = clean_phone(q)
        where = " WHERE c.name LIKE ? OR c.phone LIKE ? OR c.email LIKE ? OR c.city LIKE ?"
        params = [like, f"%{phone_q}%" if phone_q else like, like, like]
    base = (
        "SELECT c.*, (SELECT COUNT(*) FROM orders o WHERE o.customer_id = c.id) AS orders_count, "
        "(SELECT MAX(order_date) FROM orders o WHERE o.customer_id = c.id) AS last_order "
        "FROM customers c"
    )
    result = paginate(base, where, params, "c.name COLLATE NOCASE")
    return render_template("customers/index.html", result=result, q=q)


@bp.route("/new", methods=["GET", "POST"])
@permission_required("customers.create")
def create():
    errors, data = {}, {}
    if request.method == "POST":
        data, errors = _validate(request.form)
        if not errors:
            try:
                with transaction() as conn:
                    ts = now_iso()
                    cur = conn.execute(
                        "INSERT INTO customers(name, phone, email, city, address, notes, created_by, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (data["name"], data["phone"], data["email"] or None, data["city"] or None,
                         data["address"] or None, data["notes"] or None, g.user["id"], ts, ts),
                    )
                    new_id = cur.lastrowid
            except sqlite3.IntegrityError:
                errors["phone"] = "رقم الهاتف مسجل مسبقاً"
            else:
                flash("تمت إضافة العميل بنجاح.", "success")
                nxt = request.form.get("next")
                if nxt == "order":
                    return redirect(url_for("orders.create", customer_id=new_id))
                return redirect(url_for("customers.show", customer_id=new_id))
    return render_template("customers/form.html", customer=None, data=data or request.form,
                           errors=errors, next=request.values.get("next", ""))


@bp.route("/<int:customer_id>")
@permission_required("customers.view")
def show(customer_id):
    customer = _get_or_404(customer_id)
    can_orders = "orders.view" in g.perms
    result = None
    stats = None
    if can_orders:
        result = paginate(ORDER_LIST_SQL, " WHERE o.customer_id = ?", [customer_id], "o.id DESC", per_page=15)
        stats = query_one(
            "SELECT COUNT(*) AS n, COALESCE(SUM(CASE WHEN status != 'cancelled' THEN total END),0) AS spent, "
            "SUM(CASE WHEN status IN ('new','confirmed','in_progress','ready') THEN 1 ELSE 0 END) AS open_n "
            "FROM orders WHERE customer_id = ?", (customer_id,))
    return render_template("customers/show.html", customer=customer, result=result, stats=stats)


@bp.route("/<int:customer_id>/edit", methods=["GET", "POST"])
@permission_required("customers.edit")
def edit(customer_id):
    customer = _get_or_404(customer_id)
    errors, data = {}, dict(customer)
    if request.method == "POST":
        data, errors = _validate(request.form, exclude_id=customer_id)
        if not errors:
            try:
                with transaction() as conn:
                    conn.execute(
                        "UPDATE customers SET name=?, phone=?, email=?, city=?, address=?, notes=?, updated_at=? WHERE id=?",
                        (data["name"], data["phone"], data["email"] or None, data["city"] or None,
                         data["address"] or None, data["notes"] or None, now_iso(), customer_id),
                    )
            except sqlite3.IntegrityError:
                errors["phone"] = "رقم الهاتف مسجل مسبقاً"
            else:
                flash("تم حفظ تعديلات العميل.", "success")
                return redirect(url_for("customers.show", customer_id=customer_id))
    return render_template("customers/form.html", customer=customer, data=data, errors=errors, next="")


@bp.route("/<int:customer_id>/delete", methods=["POST"])
@permission_required("customers.delete")
def delete(customer_id):
    customer = _get_or_404(customer_id)
    n = query_value("SELECT COUNT(*) FROM orders WHERE customer_id = ?", (customer_id,), default=0)
    if n:
        flash(f"لا يمكن حذف العميل «{customer['name']}» لأن لديه {n} طلب/طلبات مسجلة. "
              "احذف الطلبات أولاً أو أبقِ العميل للحفاظ على السجل.", "error")
        return redirect(url_for("customers.show", customer_id=customer_id))
    try:
        with transaction() as conn:
            conn.execute("DELETE FROM customers WHERE id = ?", (customer_id,))
    except sqlite3.IntegrityError:
        flash("تعذر حذف العميل لارتباطه بطلبات.", "error")
        return redirect(url_for("customers.show", customer_id=customer_id))
    flash("تم حذف العميل.", "success")
    return redirect(url_for("customers.index"))


@bp.route("/lookup")
@permission_required("customers.view")
def lookup():
    """JSON search used by the order form's customer picker."""
    q = (request.args.get("q") or "").strip()[:60]
    if len(q) < 1:
        return jsonify([])
    like = f"%{q.replace('%', '').replace('_', '')}%"
    phone_q = clean_phone(q)
    rows = query_all(
        "SELECT id, name, phone, city FROM customers WHERE name LIKE ? OR phone LIKE ? ORDER BY name LIMIT 15",
        (like, f"%{phone_q}%" if phone_q else like),
    )
    return jsonify([dict(r) for r in rows])
