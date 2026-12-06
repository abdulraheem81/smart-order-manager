"""Money / quantity / input helpers.

Money is stored as integer thousandths of the currency unit (MONEY_SCALE)
so currencies with 0, 2 or 3 decimals are all exact.
"""
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MONEY_SCALE = 1000      # 12.5 SAR -> 12500
QTY_SCALE = 1000        # 1.5 units -> 1500
PERCENT_SCALE = 100     # 15% -> 1500

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")


def normalize_digits(value: str) -> str:
    """Convert Arabic-Indic / Persian digits and separators to ASCII."""
    if value is None:
        return ""
    return str(value).translate(_ARABIC_DIGITS).strip()


def parse_decimal(value, *, min_value=None, max_value=None, places=3):
    """Parse user input into Decimal. Raises ValueError with an Arabic message."""
    raw = normalize_digits(value).replace(",", "")
    if raw == "":
        raise ValueError("القيمة مطلوبة")
    try:
        d = Decimal(raw)
    except InvalidOperation:
        raise ValueError("قيمة رقمية غير صالحة")
    if not d.is_finite():
        raise ValueError("قيمة رقمية غير صالحة")
    if d.as_tuple().exponent < -places:
        raise ValueError(f"الحد الأقصى {places} منازل عشرية")
    if min_value is not None and d < Decimal(str(min_value)):
        raise ValueError(f"يجب ألا تقل القيمة عن {min_value}")
    if max_value is not None and d > Decimal(str(max_value)):
        raise ValueError(f"يجب ألا تزيد القيمة عن {max_value}")
    return d


def to_scaled(d: Decimal, scale: int) -> int:
    return int((d * scale).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_scaled(v: int, scale: int) -> Decimal:
    return Decimal(int(v or 0)) / Decimal(scale)


def round_div(numerator: int, denominator: int) -> int:
    """Integer division rounding half away from zero (for non-negative values)."""
    if denominator == 0:
        return 0
    q, r = divmod(numerator, denominator)
    if r * 2 >= denominator:
        q += 1
    return q


def format_money(value: int, decimals: int = 2, symbol: str = "") -> str:
    d = from_scaled(value, MONEY_SCALE)
    q = Decimal(1).scaleb(-decimals) if decimals > 0 else Decimal(1)
    d = d.quantize(q, rounding=ROUND_HALF_UP)
    text = f"{d:,.{decimals}f}"
    return f"{text} {symbol}".strip()


def format_qty(value: int) -> str:
    d = from_scaled(value, QTY_SCALE).normalize()
    text = format(d, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def format_percent(value: int) -> str:
    return format_qty(value * 10)  # percent*100 -> reuse trimming


def input_value(value: int, scale: int) -> str:
    """Scaled int -> plain string suitable for an <input> value."""
    d = from_scaled(value, scale)
    text = format(d, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def parse_date(value, *, required=True, field="التاريخ"):
    raw = normalize_digits(value)
    if not raw:
        if required:
            raise ValueError(f"{field} مطلوب")
        return None
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        raise ValueError(f"{field} غير صالح (الصيغة YYYY-MM-DD)")


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9]{7,15}$")


def clean_phone(value: str) -> str:
    raw = normalize_digits(value)
    return re.sub(r"[\s\-()]", "", raw)


def safe_excel_text(value):
    """Prevent CSV/Excel formula injection for user-supplied text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value
