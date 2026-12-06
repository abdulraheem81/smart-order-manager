from datetime import date, timedelta

from flask import Blueprint, abort, redirect, render_template, request, url_for

from ..db import query_all, query_value
from ..orders_logic import ORDER_LIST_SQL, STATUS_LABELS
from ..security import has_perm
from ..settings_store import load_settings
from ..utils import MONEY_SCALE, from_scaled

bp = Blueprint("dashboard", __name__)

PERIODS = {
    "all": "كل الفترات",
    "today": "اليوم",
    "7": "آخر 7 أيام",
    "30": "آخر 30 يوماً",
    "month": "هذا الشهر",
    "year": "هذه السنة",
}


def _period_start(period: str):
    today = date.today()
    if period == "today":
        return today.isoformat()
    if period == "7":
        return (today - timedelta(days=6)).isoformat()
    if period == "30":
        return (today - timedelta(days=29)).isoformat()
    if period == "month":
        return today.replace(day=1).isoformat()
    if period == "year":
        return today.replace(month=1, day=1).isoformat()
    return None


def _chart(range_key: str, financial: bool):
    today = date.today()
    if range_key == "12m":
        months = []
        y, m = today.year, today.month
        for _ in range(12):
            months.append(f"{y:04d}-{m:02d}")
            m -= 1
            if m == 0:
                y, m = y - 1, 12
        months.reverse()
        rows = query_all(
            "SELECT substr(order_date,1,7) AS k, COUNT(*) AS n, "
            "COALESCE(SUM(CASE WHEN status != 'cancelled' THEN total END),0) AS s "
            "FROM orders WHERE order_date >= ? GROUP BY k",
            (months[0] + "-01",),
        )
        keys = months
    else:
        keys = [(today - timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
        rows = query_all(
            "SELECT order_date AS k, COUNT(*) AS n, "
            "COALESCE(SUM(CASE WHEN status != 'cancelled' THEN total END),0) AS s "
            "FROM orders WHERE order_date >= ? GROUP BY k",
            (keys[0],),
        )
    by_key = {r["k"]: r for r in rows}
    return {
        "labels": keys,
        "orders": [by_key[k]["n"] if k in by_key else 0 for k in keys],
        "sales": [float(from_scaled(by_key[k]["s"], MONEY_SCALE)) if k in by_key else 0 for k in keys]
        if financial else None,
    }


@bp.route("/")
def index():
    if not has_perm("orders.view"):
        # Users without order access land on the first section they can use.
        if has_perm("customers.view"):
            return redirect(url_for("customers.index"))
        abort(403)
    period = request.args.get("period", "all")
    if period not in PERIODS:
        period = "all"
    chart_range = request.args.get("chart", "30d")
    if chart_range not in ("30d", "12m"):
        chart_range = "30d"
    start = _period_start(period)
    where, params = ("WHERE order_date >= ?", [start]) if start else ("", [])

    counts = {r["status"]: r["n"] for r in query_all(
        f"SELECT status, COUNT(*) AS n FROM orders {where} GROUP BY status", params)}
    total_orders = sum(counts.values())
    today_iso = date.today().isoformat()
    late = query_value(
        "SELECT COUNT(*) FROM orders WHERE status IN ('new','confirmed','in_progress','ready') "
        "AND delivery_date IS NOT NULL AND delivery_date < ?", (today_iso,), default=0)

    financial = has_perm("dashboard.financials")
    sales = delivered_sales = None
    if financial:
        sales = query_value(
            f"SELECT COALESCE(SUM(total),0) FROM orders {where} {'AND' if where else 'WHERE'} status != 'cancelled'",
            params, default=0)
        delivered_sales = query_value(
            f"SELECT COALESCE(SUM(total),0) FROM orders {where} {'AND' if where else 'WHERE'} status = 'delivered'",
            params, default=0)

    stats = {
        "total": total_orders,
        "new": counts.get("new", 0),
        "in_progress": counts.get("confirmed", 0) + counts.get("in_progress", 0) + counts.get("ready", 0),
        "in_progress_only": counts.get("in_progress", 0),
        "delivered": counts.get("delivered", 0),
        "cancelled": counts.get("cancelled", 0),
        "late": late,
        "sales": sales,
        "delivered_sales": delivered_sales,
        "by_status": {k: counts.get(k, 0) for k in STATUS_LABELS},
    }

    late_orders = query_all(
        f"{ORDER_LIST_SQL} WHERE o.status IN ('new','confirmed','in_progress','ready') "
        "AND o.delivery_date IS NOT NULL AND o.delivery_date < ? ORDER BY o.delivery_date LIMIT 6",
        (today_iso,))
    upcoming = query_all(
        f"{ORDER_LIST_SQL} WHERE o.status IN ('new','confirmed','in_progress','ready') "
        "AND o.delivery_date BETWEEN ? AND ? ORDER BY o.delivery_date LIMIT 6",
        (today_iso, (date.today() + timedelta(days=7)).isoformat()))
    recent = query_all(f"{ORDER_LIST_SQL} ORDER BY o.id DESC LIMIT 8")

    s = load_settings()
    return render_template(
        "dashboard.html",
        stats=stats, period=period, periods=PERIODS, chart_range=chart_range,
        chart=_chart(chart_range, financial),
        chart_meta={"currency": s.currency_symbol, "decimals": s.currency_decimals},
        late_orders=late_orders, upcoming=upcoming, recent=recent, financial=financial,
        has_customers=query_value("SELECT COUNT(*) FROM customers", default=0) > 0,
    )
