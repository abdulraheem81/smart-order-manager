import json
import re

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..db import transaction
from ..permissions import DEFAULT_EMPLOYEE_PERMISSIONS, PERMISSIONS
from ..security import permission_required
from ..settings_store import load_settings, save_settings
from ..utils import PERCENT_SCALE, input_value, normalize_digits, parse_decimal, to_scaled

bp = Blueprint("settings", __name__, url_prefix="/settings")


@bp.route("/", methods=["GET", "POST"])
@permission_required("settings.manage")
def index():
    s = load_settings()
    errors = {}
    if request.method == "POST":
        f = request.form
        values = {
            "store_name": f.get("store_name", "").strip(),
            "store_phone": normalize_digits(f.get("store_phone", "")),
            "store_address": f.get("store_address", "").strip(),
            "currency_code": f.get("currency_code", "").strip().upper(),
            "currency_symbol": f.get("currency_symbol", "").strip(),
            "currency_decimals": normalize_digits(f.get("currency_decimals", "")),
            "tax_enabled": "1" if f.get("tax_enabled") == "1" else "0",
            "tax_label": f.get("tax_label", "").strip() or "الضريبة",
            "order_prefix": f.get("order_prefix", "").strip().upper(),
        }
        if not values["store_name"] or len(values["store_name"]) > 100:
            errors["store_name"] = "اسم المتجر مطلوب (حتى 100 حرف)"
        if len(values["store_phone"]) > 30:
            errors["store_phone"] = "رقم الهاتف طويل جداً"
        if len(values["store_address"]) > 300:
            errors["store_address"] = "العنوان طويل جداً"
        if not re.fullmatch(r"[A-Z]{3}", values["currency_code"]):
            errors["currency_code"] = "رمز العملة 3 أحرف لاتينية (ISO) مثل SAR أو YER أو USD"
        if not values["currency_symbol"] or len(values["currency_symbol"]) > 8:
            errors["currency_symbol"] = "رمز العرض مطلوب (حتى 8 أحرف)"
        if values["currency_decimals"] not in ("0", "1", "2", "3"):
            errors["currency_decimals"] = "عدد المنازل العشرية من 0 إلى 3"
        if len(values["tax_label"]) > 40:
            errors["tax_label"] = "اسم الضريبة طويل جداً"
        if not re.fullmatch(r"[A-Z0-9]{1,8}", values["order_prefix"]):
            errors["order_prefix"] = "بادئة رقم الطلب: حتى 8 أحرف لاتينية أو أرقام"
        try:
            rate = parse_decimal(f.get("tax_rate", "0") or "0", min_value=0, max_value=100, places=2)
            values["tax_rate"] = str(to_scaled(rate, PERCENT_SCALE))
        except ValueError as e:
            errors["tax_rate"] = f"نسبة الضريبة: {e}"
        perms = [p for p in f.getlist("employee_permissions") if p in PERMISSIONS]
        values["employee_permissions"] = json.dumps(perms)

        if not errors:
            with transaction() as conn:
                save_settings(conn, values)
            flash("تم حفظ الإعدادات. التغييرات تنطبق على الطلبات الجديدة فقط.", "success")
            return redirect(url_for("settings.index"))
        form = {**values, "tax_rate": f.get("tax_rate", ""), "employee_permissions": perms}
    else:
        form = {**s.raw, "tax_rate": input_value(s.tax_rate, PERCENT_SCALE),
                "employee_permissions": s.employee_permissions}
    return render_template("settings/index.html", form=form, errors=errors, permissions=PERMISSIONS,
                           default_perms=DEFAULT_EMPLOYEE_PERMISSIONS)
