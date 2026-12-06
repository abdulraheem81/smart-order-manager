"""Order business rules: statuses, totals, numbering, validation and search."""
from dataclasses import dataclass, field
from datetime import date

from .utils import (
    MONEY_SCALE, PERCENT_SCALE, QTY_SCALE,
    parse_date, parse_decimal, round_div, to_scaled,
)

STATUS_LABELS = {
    "new": "جديد",
    "confirmed": "تم التأكيد",
    "in_progress": "قيد التنفيذ",
    "ready": "جاهز للتسليم",
    "delivered": "تم التسليم",
    "cancelled": "ملغي",
}
STATUS_COLORS = {
    "new": "blue",
    "confirmed": "indigo",
    "in_progress": "amber",
    "ready": "teal",
    "delivered": "green",
    "cancelled": "gray",
}
STATUS_ORDER = list(STATUS_LABELS)
OPEN_STATUSES = ("new", "confirmed", "in_progress", "ready")
TERMINAL_STATUSES = ("delivered", "cancelled")

# Allowed transitions. Moving one step back is allowed to correct mistakes;
# delivered/cancelled are final.
TRANSITIONS = {
    "new": ["confirmed", "in_progress", "cancelled"],
    "confirmed": ["in_progress", "ready", "new", "cancelled"],
    "in_progress": ["ready", "confirmed", "cancelled"],
    "ready": ["delivered", "in_progress", "cancelled"],
    "delivered": [],
    "cancelled": [],
}

MAX_ITEMS = 100


@dataclass
class OrderInput:
    customer_id: int | None = None
    order_date: str | None = None
    delivery_date: str | None = None
    notes: str = ""
    discount_type: str = "amount"
    discount_value: int = 0
    tax_enabled: bool = False
    tax_rate: int = 0
    items: list = field(default_factory=list)  # dicts: description, quantity, unit_price, line_total
    subtotal: int = 0
    discount_amount: int = 0
    tax_amount: int = 0
    total: int = 0


def compute_totals(items, discount_type, discount_value, tax_enabled, tax_rate):
    """All arguments in scaled integers. Returns (items, subtotal, discount, tax, total)."""
    subtotal = 0
    for it in items:
        it["line_total"] = round_div(it["quantity"] * it["unit_price"], QTY_SCALE)
        subtotal += it["line_total"]
    if discount_type == "percent":
        discount = round_div(subtotal * discount_value, 100 * PERCENT_SCALE)
    else:
        discount = discount_value
    discount = min(discount, subtotal)
    taxable = subtotal - discount
    tax = round_div(taxable * tax_rate, 100 * PERCENT_SCALE) if tax_enabled else 0
    return items, subtotal, discount, tax, taxable + tax


def parse_order_form(form, settings, *, existing_tax_rate=None):
    """Validate the posted order form. Returns (OrderInput, errors)."""
    data = OrderInput()
    errors = {}

    try:
        data.customer_id = int(form.get("customer_id", ""))
    except ValueError:
        errors["customer_id"] = "اختر العميل"

    try:
        data.order_date = parse_date(form.get("order_date"), field="تاريخ الطلب")
    except ValueError as e:
        errors["order_date"] = str(e)
    try:
        data.delivery_date = parse_date(form.get("delivery_date"), required=False, field="تاريخ التسليم")
    except ValueError as e:
        errors["delivery_date"] = str(e)
    if data.order_date and data.delivery_date and data.delivery_date < data.order_date:
        errors["delivery_date"] = "تاريخ التسليم لا يمكن أن يسبق تاريخ الطلب"

    data.notes = form.get("notes", "").strip()
    if len(data.notes) > 2000:
        errors["notes"] = "الملاحظات طويلة جداً (الحد 2000 حرف)"

    descriptions = form.getlist("item_description")
    quantities = form.getlist("item_quantity")
    prices = form.getlist("item_price")
    if not (len(descriptions) == len(quantities) == len(prices)):
        errors["items"] = "بيانات البنود غير مكتملة"
        descriptions, quantities, prices = [], [], []

    item_errors = []
    for idx, (desc, qty, price) in enumerate(zip(descriptions, quantities, prices), start=1):
        desc = desc.strip()
        if not desc and not qty.strip() and not price.strip():
            continue  # fully empty row — ignore
        row = {"description": desc}
        if not desc:
            item_errors.append(f"البند {idx}: الوصف مطلوب")
        elif len(desc) > 200:
            item_errors.append(f"البند {idx}: الوصف طويل جداً")
        try:
            q = parse_decimal(qty, min_value="0.001", max_value=1_000_000, places=3)
            row["quantity"] = to_scaled(q, QTY_SCALE)
        except ValueError as e:
            item_errors.append(f"البند {idx} (الكمية): {e}")
            row["quantity"] = 0
        try:
            p = parse_decimal(price, min_value=0, max_value=1_000_000_000, places=3)
            row["unit_price"] = to_scaled(p, MONEY_SCALE)
        except ValueError as e:
            item_errors.append(f"البند {idx} (السعر): {e}")
            row["unit_price"] = 0
        data.items.append(row)

    if item_errors:
        errors["items"] = " — ".join(item_errors)
    elif not data.items:
        errors["items"] = "أضف بنداً واحداً على الأقل"
    elif len(data.items) > MAX_ITEMS:
        errors["items"] = f"الحد الأقصى {MAX_ITEMS} بنداً للطلب"

    data.discount_type = form.get("discount_type", "amount")
    if data.discount_type not in ("amount", "percent"):
        data.discount_type = "amount"
    raw_discount = form.get("discount_value", "").strip()
    if raw_discount:
        try:
            if data.discount_type == "percent":
                d = parse_decimal(raw_discount, min_value=0, max_value=100, places=2)
                data.discount_value = to_scaled(d, PERCENT_SCALE)
            else:
                d = parse_decimal(raw_discount, min_value=0, max_value=1_000_000_000, places=3)
                data.discount_value = to_scaled(d, MONEY_SCALE)
        except ValueError as e:
            errors["discount_value"] = f"الخصم: {e}"

    data.tax_enabled = form.get("tax_enabled") == "1"
    # Tax rate is a snapshot: new orders take the current setting, existing
    # orders keep the rate they were created with.
    data.tax_rate = existing_tax_rate if existing_tax_rate is not None else settings.tax_rate

    if "items" not in errors:
        _, data.subtotal, data.discount_amount, data.tax_amount, data.total = compute_totals(
            data.items, data.discount_type, data.discount_value, data.tax_enabled, data.tax_rate
        )
        if data.discount_type == "amount" and data.discount_value > data.subtotal:
            errors["discount_value"] = "الخصم لا يمكن أن يتجاوز المجموع الفرعي"
    return data, errors


def next_order_number(conn, prefix: str, on_date: str) -> str:
    """Atomic yearly sequence: PREFIX-YYYY-00001. Must run inside a transaction."""
    year = (on_date or date.today().isoformat())[:4]
    key = f"order:{year}"
    conn.execute(
        "INSERT INTO sequences(name, value) VALUES (?, 0) ON CONFLICT(name) DO NOTHING", (key,)
    )
    conn.execute("UPDATE sequences SET value = value + 1 WHERE name = ?", (key,))
    value = conn.execute("SELECT value FROM sequences WHERE name = ?", (key,)).fetchone()[0]
    while True:  # guard against a manually inserted collision
        number = f"{prefix}-{year}-{value:05d}"
        if not conn.execute("SELECT 1 FROM orders WHERE order_number = ?", (number,)).fetchone():
            return number
        conn.execute("UPDATE sequences SET value = value + 1 WHERE name = ?", (key,))
        value += 1


def is_late(order) -> bool:
    return (
        order["status"] in OPEN_STATUSES
        and bool(order["delivery_date"])
        and order["delivery_date"] < date.today().isoformat()
    )


@dataclass
class OrderFilters:
    q: str = ""
    status: str = ""
    date_from: str = ""
    date_to: str = ""
    late: bool = False
    customer_id: int | None = None

    @classmethod
    def from_args(cls, args):
        f = cls()
        f.q = (args.get("q") or "").strip()[:100]
        st = args.get("status") or ""
        f.status = st if st in STATUS_LABELS else ""
        for attr in ("date_from", "date_to"):
            try:
                setattr(f, attr, parse_date(args.get(attr), required=False) or "")
            except ValueError:
                setattr(f, attr, "")
        f.late = args.get("late") == "1"
        try:
            f.customer_id = int(args["customer_id"]) if args.get("customer_id") else None
        except ValueError:
            f.customer_id = None
        return f

    def as_args(self) -> dict:
        out = {}
        if self.q:
            out["q"] = self.q
        if self.status:
            out["status"] = self.status
        if self.date_from:
            out["date_from"] = self.date_from
        if self.date_to:
            out["date_to"] = self.date_to
        if self.late:
            out["late"] = "1"
        if self.customer_id:
            out["customer_id"] = self.customer_id
        return out

    def where(self):
        clauses, params = [], []
        if self.q:
            from .utils import clean_phone
            like = f"%{_escape_like(self.q)}%"
            phone_q = clean_phone(self.q)
            phone_like = f"%{_escape_like(phone_q)}%" if phone_q else like
            clauses.append(
                "(o.order_number LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\' OR c.phone LIKE ? ESCAPE '\\')"
            )
            params += [like, like, phone_like]
        if self.status:
            clauses.append("o.status = ?")
            params.append(self.status)
        if self.date_from:
            clauses.append("o.order_date >= ?")
            params.append(self.date_from)
        if self.date_to:
            clauses.append("o.order_date <= ?")
            params.append(self.date_to)
        if self.late:
            clauses.append(
                "o.status IN ('new','confirmed','in_progress','ready') "
                "AND o.delivery_date IS NOT NULL AND o.delivery_date < ?"
            )
            params.append(date.today().isoformat())
        if self.customer_id:
            clauses.append("o.customer_id = ?")
            params.append(self.customer_id)
        sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        return sql, params


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


ORDER_LIST_SQL = (
    "SELECT o.*, c.name AS customer_name, c.phone AS customer_phone "
    "FROM orders o JOIN customers c ON c.id = o.customer_id"
)
