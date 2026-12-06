import io
from datetime import date, datetime

from flask import Blueprint, render_template, request, send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..db import query_all, query_one
from ..orders_logic import ORDER_LIST_SQL, STATUS_LABELS, OrderFilters, is_late
from ..security import has_perm, permission_required
from ..settings_store import load_settings
from ..utils import MONEY_SCALE, from_scaled, safe_excel_text
from .common import paginate

bp = Blueprint("reports", __name__, url_prefix="/reports")

EXPORT_LIMIT = 50_000


def _summary(where, params):
    row = query_one(
        "SELECT COUNT(*) AS n, "
        "COALESCE(SUM(CASE WHEN o.status != 'cancelled' THEN o.total END),0) AS sales, "
        "COALESCE(SUM(CASE WHEN o.status = 'delivered' THEN o.total END),0) AS delivered, "
        "COALESCE(SUM(CASE WHEN o.status != 'cancelled' THEN o.discount_amount END),0) AS discounts, "
        "COALESCE(SUM(CASE WHEN o.status != 'cancelled' THEN o.tax_amount END),0) AS taxes "
        f"FROM orders o JOIN customers c ON c.id = o.customer_id{where}", params)
    by_status = {r["status"]: r["n"] for r in query_all(
        f"SELECT o.status, COUNT(*) AS n FROM orders o JOIN customers c ON c.id = o.customer_id{where} "
        "GROUP BY o.status", params)}
    return row, by_status


@bp.route("/")
@permission_required("reports.view", "orders.view")
def index():
    filters = OrderFilters.from_args(request.args)
    where, params = filters.where()
    summary, by_status = _summary(where, params)
    result = paginate(ORDER_LIST_SQL, where, params, "o.order_date DESC, o.id DESC", per_page=25)
    return render_template("reports/index.html", filters=filters, summary=summary, by_status=by_status,
                           result=result, is_late=is_late, financial=has_perm("dashboard.financials"))


def _export_rows(filters):
    where, params = filters.where()
    return query_all(f"{ORDER_LIST_SQL}{where} ORDER BY o.order_date DESC, o.id DESC LIMIT ?",
                     [*params, EXPORT_LIMIT])


def _filters_description(f: OrderFilters) -> str:
    parts = []
    if f.q:
        parts.append(f"بحث: {f.q}")
    if f.status:
        parts.append(f"الحالة: {STATUS_LABELS[f.status]}")
    if f.date_from:
        parts.append(f"من: {f.date_from}")
    if f.date_to:
        parts.append(f"إلى: {f.date_to}")
    if f.late:
        parts.append("المتأخرة فقط")
    return " | ".join(parts) or "جميع الطلبات"


@bp.route("/export.xlsx")
@permission_required("reports.export", "orders.view")
def export_xlsx():
    s = load_settings()
    filters = OrderFilters.from_args(request.args)
    rows = _export_rows(filters)
    money_fmt = "#,##0" + ("." + "0" * s.currency_decimals if s.currency_decimals else "")

    wb = Workbook()
    ws = wb.active
    ws.title = "الطلبات"
    ws.sheet_view.rightToLeft = True

    title_font = Font(bold=True, size=14)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="2F5D62")
    thin = Side(style="thin", color="D0D7DE")
    border = Border(top=thin, bottom=thin, left=thin, right=thin)

    ws["A1"] = f"تقرير الطلبات — {s.store_name}"
    ws["A1"].font = title_font
    ws["A2"] = f"تاريخ التصدير: {datetime.now():%Y-%m-%d %H:%M}   |   {_filters_description(filters)}"
    ws["A3"] = f"العملة: {s.currency_code}"

    headers = ["رقم الطلب", "العميل", "الهاتف", "تاريخ الطلب", "تاريخ التسليم", "الحالة", "متأخر",
               "المجموع الفرعي", "الخصم", "الضريبة", "الإجمالي", "العملة", "ملاحظات"]
    header_row = 5
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=col, value=h)
        cell.font, cell.fill, cell.border = head_font, head_fill, border
        cell.alignment = Alignment(horizontal="center", vertical="center")

    r = header_row
    for o in rows:
        r += 1
        values = [
            o["order_number"], safe_excel_text(o["customer_name"]), safe_excel_text(o["customer_phone"]),
            o["order_date"], o["delivery_date"] or "", STATUS_LABELS[o["status"]],
            "نعم" if is_late(o) else "",
            float(from_scaled(o["subtotal"], MONEY_SCALE)), float(from_scaled(o["discount_amount"], MONEY_SCALE)),
            float(from_scaled(o["tax_amount"], MONEY_SCALE)), float(from_scaled(o["total"], MONEY_SCALE)),
            o["currency"], safe_excel_text(o["notes"] or ""),
        ]
        for col, v in enumerate(values, start=1):
            cell = ws.cell(row=r, column=col, value=v)
            cell.border = border
            if 8 <= col <= 11:
                cell.number_format = money_fmt

    if rows:
        r += 1
        ws.cell(row=r, column=1, value="الإجمالي (دون الملغاة)").font = Font(bold=True)
        for col in (8, 9, 10, 11):
            letter = get_column_letter(col)
            cell = ws.cell(
                row=r, column=col,
                value=f'=SUMIFS({letter}{header_row + 1}:{letter}{r - 1},F{header_row + 1}:F{r - 1},"<>ملغي")')
            cell.font, cell.number_format, cell.border = Font(bold=True), money_fmt, border

    widths = [18, 26, 16, 13, 13, 14, 8, 15, 12, 12, 15, 8, 40]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    ws.auto_filter.ref = f"A{header_row}:{get_column_letter(len(headers))}{max(r, header_row)}"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf, as_attachment=True,
        download_name=f"orders-report-{date.today().isoformat()}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@bp.route("/print")
@permission_required("reports.export", "orders.view")
def print_report():
    """Print-optimised report: the browser's “Save as PDF” produces the PDF."""
    filters = OrderFilters.from_args(request.args)
    where, params = filters.where()
    rows = _export_rows(filters)
    summary, by_status = _summary(where, params)
    return render_template("reports/print.html", rows=rows, summary=summary, by_status=by_status,
                           filters_text=_filters_description(filters), is_late=is_late,
                           generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
                           truncated=len(rows) >= EXPORT_LIMIT)
