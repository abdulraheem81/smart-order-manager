from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..db import now_iso, query_all, query_one, transaction
from ..orders_logic import (
    ORDER_LIST_SQL, STATUS_LABELS, TERMINAL_STATUSES, TRANSITIONS,
    OrderFilters, is_late, next_order_number, parse_order_form,
)
from ..security import permission_required
from ..settings_store import load_settings
from ..utils import MONEY_SCALE, PERCENT_SCALE, QTY_SCALE, input_value
from .common import paginate

bp = Blueprint("orders", __name__, url_prefix="/orders")


def _get_order_or_404(order_id):
    order = query_one(
        "SELECT o.*, c.name AS customer_name, c.phone AS customer_phone, c.email AS customer_email, "
        "c.city AS customer_city, c.address AS customer_address, u.full_name AS created_by_name "
        "FROM orders o JOIN customers c ON c.id = o.customer_id "
        "LEFT JOIN users u ON u.id = o.created_by WHERE o.id = ?", (order_id,))
    if order is None:
        abort(404)
    return order


def _items(order_id):
    return query_all("SELECT * FROM order_items WHERE order_id = ? ORDER BY position, id", (order_id,))


def _form_state_from_order(order, items):
    """Build the values shown in the edit form from a stored order."""
    disc_scale = PERCENT_SCALE if order["discount_type"] == "percent" else MONEY_SCALE
    return {
        "customer_id": order["customer_id"],
        "customer_label": f"{order['customer_name']} — {order['customer_phone']}",
        "order_date": order["order_date"],
        "delivery_date": order["delivery_date"] or "",
        "notes": order["notes"] or "",
        "discount_type": order["discount_type"],
        "discount_value": input_value(order["discount_value"], disc_scale) if order["discount_value"] else "",
        "tax_enabled": bool(order["tax_enabled"]),
        "items": [
            {"description": it["description"],
             "quantity": input_value(it["quantity"], QTY_SCALE),
             "price": input_value(it["unit_price"], MONEY_SCALE)}
            for it in items
        ],
    }


def _form_state_from_post(form):
    customer = None
    try:
        customer = query_one("SELECT id, name, phone FROM customers WHERE id = ?", (int(form.get("customer_id", "")),))
    except ValueError:
        pass
    return {
        "customer_id": customer["id"] if customer else "",
        "customer_label": f"{customer['name']} — {customer['phone']}" if customer else "",
        "order_date": form.get("order_date", ""),
        "delivery_date": form.get("delivery_date", ""),
        "notes": form.get("notes", ""),
        "discount_type": form.get("discount_type", "amount"),
        "discount_value": form.get("discount_value", ""),
        "tax_enabled": form.get("tax_enabled") == "1",
        "items": [
            {"description": d, "quantity": q, "price": p}
            for d, q, p in zip(form.getlist("item_description"), form.getlist("item_quantity"),
                               form.getlist("item_price"))
        ],
    }


@bp.route("/")
@permission_required("orders.view")
def index():
    filters = OrderFilters.from_args(request.args)
    where, params = filters.where()
    result = paginate(ORDER_LIST_SQL, where, params, "o.id DESC")
    return render_template("orders/index.html", result=result, filters=filters, is_late=is_late)


@bp.route("/new", methods=["GET", "POST"])
@permission_required("orders.create")
def create():
    s = load_settings()
    errors = {}
    if request.method == "POST":
        data, errors = parse_order_form(request.form, s)
        customer = None
        if data.customer_id:
            customer = query_one("SELECT id FROM customers WHERE id = ?", (data.customer_id,))
            if customer is None:
                errors["customer_id"] = "العميل المحدد غير موجود"
        if not errors:
            with transaction() as conn:
                ts = now_iso()
                number = next_order_number(conn, s.order_prefix, data.order_date)
                cur = conn.execute(
                    "INSERT INTO orders(order_number, customer_id, status, order_date, delivery_date, subtotal, "
                    "discount_type, discount_value, discount_amount, tax_enabled, tax_rate, tax_amount, total, "
                    "currency, notes, created_by, created_at, updated_at) "
                    "VALUES (?, ?, 'new', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (number, data.customer_id, data.order_date, data.delivery_date, data.subtotal,
                     data.discount_type, data.discount_value, data.discount_amount, int(data.tax_enabled),
                     data.tax_rate, data.tax_amount, data.total, s.currency_code, data.notes or None,
                     g.user["id"], ts, ts),
                )
                order_id = cur.lastrowid
                _insert_items(conn, order_id, data.items)
                conn.execute(
                    "INSERT INTO order_status_history(order_id, from_status, to_status, note, changed_by, changed_at) "
                    "VALUES (?, NULL, 'new', 'إنشاء الطلب', ?, ?)", (order_id, g.user["id"], ts))
            flash(f"تم إنشاء الطلب {number} بنجاح.", "success")
            return redirect(url_for("orders.show", order_id=order_id))
        state = _form_state_from_post(request.form)
    else:
        state = {
            "customer_id": "", "customer_label": "", "order_date": date.today().isoformat(),
            "delivery_date": "", "notes": "", "discount_type": "amount", "discount_value": "",
            "tax_enabled": s.tax_enabled, "items": [{"description": "", "quantity": "1", "price": ""}],
        }
        cid = request.args.get("customer_id", "")
        if cid.isdigit():
            c = query_one("SELECT id, name, phone FROM customers WHERE id = ?", (int(cid),))
            if c:
                state["customer_id"], state["customer_label"] = c["id"], f"{c['name']} — {c['phone']}"
    return render_template("orders/form.html", order=None, state=state, errors=errors,
                           tax_rate=s.tax_rate)


def _insert_items(conn, order_id, items):
    for pos, it in enumerate(items):
        conn.execute(
            "INSERT INTO order_items(order_id, position, description, quantity, unit_price, line_total) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (order_id, pos, it["description"], it["quantity"], it["unit_price"], it["line_total"]))


@bp.route("/<int:order_id>")
@permission_required("orders.view")
def show(order_id):
    order = _get_order_or_404(order_id)
    history = query_all(
        "SELECT h.*, u.full_name AS user_name FROM order_status_history h "
        "LEFT JOIN users u ON u.id = h.changed_by WHERE h.order_id = ? ORDER BY h.id DESC", (order_id,))
    return render_template("orders/show.html", order=order, items=_items(order_id), history=history,
                           transitions=TRANSITIONS[order["status"]], late=is_late(order))


@bp.route("/<int:order_id>/edit", methods=["GET", "POST"])
@permission_required("orders.edit")
def edit(order_id):
    order = _get_order_or_404(order_id)
    if order["status"] in TERMINAL_STATUSES:
        flash(f"لا يمكن تعديل طلب حالته «{STATUS_LABELS[order['status']]}».", "error")
        return redirect(url_for("orders.show", order_id=order_id))
    s = load_settings()
    errors = {}
    if request.method == "POST":
        # Keep the original tax rate snapshot; if tax is being enabled for the
        # first time on this order, use the current setting.
        existing_rate = order["tax_rate"] if order["tax_enabled"] else s.tax_rate
        data, errors = parse_order_form(request.form, s, existing_tax_rate=existing_rate)
        if data.customer_id and not query_one("SELECT 1 FROM customers WHERE id = ?", (data.customer_id,)):
            errors["customer_id"] = "العميل المحدد غير موجود"
        if not errors:
            with transaction() as conn:
                current = conn.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
                if current is None or current["status"] in TERMINAL_STATUSES:
                    abort(409)
                conn.execute(
                    "UPDATE orders SET customer_id=?, order_date=?, delivery_date=?, subtotal=?, discount_type=?, "
                    "discount_value=?, discount_amount=?, tax_enabled=?, tax_rate=?, tax_amount=?, total=?, notes=?, "
                    "updated_at=? WHERE id=?",
                    (data.customer_id, data.order_date, data.delivery_date, data.subtotal, data.discount_type,
                     data.discount_value, data.discount_amount, int(data.tax_enabled), data.tax_rate,
                     data.tax_amount, data.total, data.notes or None, now_iso(), order_id))
                conn.execute("DELETE FROM order_items WHERE order_id = ?", (order_id,))
                _insert_items(conn, order_id, data.items)
            flash("تم حفظ تعديلات الطلب.", "success")
            return redirect(url_for("orders.show", order_id=order_id))
        state = _form_state_from_post(request.form)
    else:
        state = _form_state_from_order(order, _items(order_id))
    tax_rate = order["tax_rate"] if order["tax_enabled"] else s.tax_rate
    return render_template("orders/form.html", order=order, state=state, errors=errors, tax_rate=tax_rate)


@bp.route("/<int:order_id>/status", methods=["POST"])
@permission_required("orders.status")
def change_status(order_id):
    new_status = request.form.get("status", "")
    note = (request.form.get("note") or "").strip()[:500]
    with transaction() as conn:
        row = conn.execute("SELECT status, order_number FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            abort(404)
        old = row["status"]
        if new_status not in TRANSITIONS.get(old, []):
            flash(f"لا يمكن نقل الطلب من «{STATUS_LABELS[old]}» إلى «{STATUS_LABELS.get(new_status, new_status)}».",
                  "error")
            return redirect(url_for("orders.show", order_id=order_id))
        if new_status == "cancelled" and not note:
            flash("يرجى كتابة سبب الإلغاء في حقل الملاحظة.", "error")
            return redirect(url_for("orders.show", order_id=order_id))
        ts = now_iso()
        conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE id = ?", (new_status, ts, order_id))
        conn.execute(
            "INSERT INTO order_status_history(order_id, from_status, to_status, note, changed_by, changed_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (order_id, old, new_status, note or None, g.user["id"], ts))
    flash(f"تم تحديث حالة الطلب {row['order_number']} إلى «{STATUS_LABELS[new_status]}».", "success")
    return redirect(url_for("orders.show", order_id=order_id))


@bp.route("/<int:order_id>/delete", methods=["POST"])
@permission_required("orders.delete")
def delete(order_id):
    order = _get_order_or_404(order_id)
    with transaction() as conn:
        conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    flash(f"تم حذف الطلب {order['order_number']} نهائياً.", "success")
    return redirect(url_for("orders.index"))


@bp.route("/<int:order_id>/print")
@permission_required("orders.view")
def print_view(order_id):
    order = _get_order_or_404(order_id)
    return render_template("orders/print.html", order=order, items=_items(order_id))
