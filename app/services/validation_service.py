from datetime import date
from enum import Enum
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

from app.models.models import TreatmentCategory


TREATMENT_CATEGORY_ALIASES = {
    "ana_islemler": "ana_islemler",
    "ana işlemler": "ana_islemler",
    "ana islemler": "ana_islemler",
    "ana": "ana_islemler",
    "ekstra_islemler": "ekstra_islemler",
    "ekstra işlemler": "ekstra_islemler",
    "ekstra islemler": "ekstra_islemler",
    "ekstra": "ekstra_islemler",
}

VALID_CURRENCIES = ("TL", "EUR", "USD")

_TR_LOWER_TRANSLATION = str.maketrans({"I": "ı", "İ": "i"})
_TR_UPPER_TRANSLATION = str.maketrans({"i": "İ", "ı": "I"})
_NAME_TITLES = {
    "dr": "Dr.",
    "dt": "Dt.",
    "uzm": "Uzm.",
    "prof": "Prof.",
    "doç": "Doç.",
}
_EMPTY_OPTIONAL_TEXTS = {"none", "null", "yok", "-", "[]"}


def normalize_optional_text(value: object) -> str | None:
    """Collapse empty/legacy placeholder values into a real database NULL."""
    clean = str(value or "").strip()
    if not clean or clean.casefold() in _EMPTY_OPTIONAL_TEXTS:
        return None
    return clean


def normalize_display_name(value: object) -> str:
    """Apply Turkish-aware title casing while preserving short abbreviations."""
    clean = " ".join(str(value or "").strip().split())
    if not clean:
        return ""

    def normalize_token(token: str) -> str:
        title_key = token.rstrip(".").translate(_TR_LOWER_TRANSLATION).lower()
        if title_key in _NAME_TITLES:
            return _NAME_TITLES[title_key]

        letters = "".join(char for char in token if char.isalpha())
        if letters.isupper() and len(letters) <= 3:
            return token

        parts = re.split(r"([-’'])", token)
        for index, part in enumerate(parts):
            if not part or part in {"-", "'", "’"}:
                continue
            lowered = part.translate(_TR_LOWER_TRANSLATION).lower()
            parts[index] = lowered[0].translate(_TR_UPPER_TRANSLATION).upper() + lowered[1:]
        return "".join(parts)

    return " ".join(normalize_token(token) for token in clean.split(" "))


def format_tr_phone(value: object) -> str:
    """Format Turkish mobile numbers for display without changing stored data."""
    raw = str(value or "").strip()
    digits = "".join(char for char in raw if char.isdigit())
    if len(digits) == 12 and digits.startswith("90"):
        local = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        local = digits[1:]
    elif len(digits) == 10:
        local = digits
    else:
        return raw
    return f"+90 {local[:3]} {local[3:6]} {local[6:8]} {local[8:]}"


def format_whatsapp_url(value: object) -> str:
    """Format phone number as a direct https://wa.me/ URL for WhatsApp messaging."""
    raw = str(value or "").strip()
    digits = "".join(char for char in raw if char.isdigit())
    if len(digits) == 10:
        digits = "90" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "90" + digits[1:]
    elif len(digits) == 12 and digits.startswith("90"):
        pass
    else:
        return f"https://wa.me/{digits}" if digits else "#"
    return f"https://wa.me/{digits}"


def normalize_whatsapp_jid(value: object) -> str | None:
    """Format phone number as a valid WhatsApp JID (e.g. 905551234567@s.whatsapp.net)."""
    raw = str(value or "").strip()
    digits = "".join(char for char in raw if char.isdigit())
    if not digits:
        return None
    if len(digits) == 10:
        digits = "90" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "90" + digits[1:]
    elif len(digits) == 12 and digits.startswith("90"):
        pass
    else:
        return f"{digits}@s.whatsapp.net"
    return f"{digits}@s.whatsapp.net"


def normalize_treatment_fields(name, description, category, price_eur, currency=None):
    """Validate treatment input identically for forms, JSON and spreadsheets."""
    clean_name = str(name or "").strip()
    clean_description = str(description or "").strip() or None
    raw_category = str(category or "other").strip().lower()
    clean_category = TREATMENT_CATEGORY_ALIASES.get(raw_category)

    if not clean_name or len(clean_name) > 200:
        raise ValueError("İşlem adı 1–200 karakter olmalıdır.")
    if clean_description and len(clean_description) > 2000:
        raise ValueError("İşlem açıklaması 2000 karakteri aşamaz.")
    if clean_category not in TreatmentCategory.ALL:
        raise ValueError("Geçersiz işlem kategorisi.")

    price = parse_decimal(price_eur)
    if price is None:
        raise ValueError("Geçersiz işlem fiyatı; sayısal olmalıdır.")
    if price < 0:
        raise ValueError("İşlem fiyatı negatif olamaz.")

    clean_currency = str(currency or "TL").strip().upper()
    if clean_currency not in VALID_CURRENCIES:
        clean_currency = "TL"

    return clean_name, clean_description, clean_category, price, clean_currency


def parse_date(date_str: str) -> date | None:
    """Safely parse an ISO date string, returning None if malformed or empty."""
    if not date_str:
        return None
    try:
        return date.fromisoformat(date_str.strip())
    except ValueError:
        return None


def parse_decimal(val_str: str, scale: str = "0.01") -> Decimal | None:
    """Parse user-entered decimal values without binary floating-point conversion."""
    if not val_str:
        return None
    try:
        value = Decimal(str(val_str).strip().replace(",", "."))
        if not value.is_finite():
            return None
        return value.quantize(Decimal(scale), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return None


def parse_int(val_str: str) -> int | None:
    """Safely parse a string value to integer, returning None if malformed or empty."""
    if not val_str:
        return None
    try:
        return int(val_str.strip())
    except (ValueError, TypeError):
        return None


def parse_enum(enum_class: type[Enum], val: str) -> Enum | None:
    """Safely parse a string value to an enum member, returning None if malformed or empty."""
    if not val:
        return None
    try:
        # Support either string value or name matching
        val_clean = val.strip()
        try:
            return enum_class(val_clean)
        except ValueError:
            return enum_class[val_clean]
    except (ValueError, KeyError, TypeError):
        return None


def neutralize_formula_prefix(value: object) -> object:
    """Defuse a leading '=' in free-text imported from Excel.

    A cell value starting with '=' is interpreted as a formula by every
    major spreadsheet application, so if this text is ever re-exported to
    Excel/CSV later, an imported name/note could execute arbitrary
    formulas for whoever opens that export ("CSV/Excel injection"). Only
    guards '=' — not '+'/'-'/'@' — because those are also legitimate
    leading characters for real data this app imports (e.g. phone numbers
    starting with '+'), and callers should only apply this to genuinely
    free-text fields (name, notes, address, description), not phone/email.

    Non-string cell values (numbers, None, etc., as openpyxl can hand
    back for any column) pass through unchanged rather than raising.
    """
    if isinstance(value, str) and value.startswith("="):
        return "'" + value
    return value


def year_arg(value: object) -> int:
    """`request.args.get(..., type=year_arg)`: 2000–2100 dışı değerde varsayılana düşer."""
    year = int(str(value))
    if not 2000 <= year <= 2100:
        raise ValueError("year out of range")
    return year


def month_arg(value: object) -> int:
    """`request.args.get(..., type=month_arg)`: 1–12 dışı değerde varsayılana düşer."""
    month = int(str(value))
    if not 1 <= month <= 12:
        raise ValueError("month out of range")
    return month
