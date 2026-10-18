"""İş emrinin kalem kalem TL dökümü (hesap özeti PDF'i ve ekranlar için).

Aparey ve ekstra işlemler doktora tek liste olarak gösterilir. Kalemler
iş emrinde katalog fiyatı ve para birimiyle saklanır; TL karşılığı kaydedilen
kurla yeniden hesaplanır. Kalemlerin toplamı her zaman iş emrinin kayıtlı
tutarına eşit olur:

- kuruş düzeyindeki yuvarlama farkı son kaleme eklenir;
- daha büyük fark (elle değiştirilmiş fiyat, eksik kur) ayrı bir
  "Fiyat düzeltmesi" satırı olarak gösterilir, gizlenmez;
- tamir/garanti işlerinde kalemler ücretsiz gösterilir.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from app.models.models import WorkOrder, money

ROUNDING_TOLERANCE_PER_ITEM = Decimal("0.01")


@dataclass(frozen=True)
class LineItem:
    name: str
    amount: Decimal
    is_adjustment: bool = False


def _catalog_items(raw: str | None) -> list[dict] | None:
    """Katalog seçimi JSON'u ise kalem listesi; düz metinse None."""
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        return None
    return [item for item in value if str(item.get("name", "")).strip()]


def _usd_rate_for(wo: WorkOrder, uses_eur: bool) -> Decimal | None:
    if wo.usd_rate_applied:
        return Decimal(wo.usd_rate_applied)
    if wo.exchange_rate_applied and not uses_eur:
        return Decimal(wo.exchange_rate_applied)
    from app.services.exchange_service import get_rate_for_date

    rate = get_rate_for_date(wo.work_date)
    return Decimal(rate.usd_to_try) if rate is not None and rate.usd_to_try else None


def _to_try(price: Decimal, currency: str, eur_rate: Decimal | None, usd_rate: Decimal | None) -> Decimal | None:
    if currency == "EUR":
        return money(price * eur_rate) if eur_rate else None
    if currency == "USD":
        return money(price * usd_rate) if usd_rate else None
    return money(price)


def _group_lines(
    items: list[dict], total: Decimal, eur_rate: Decimal | None, usd_rate: Decimal | None
) -> list[LineItem]:
    lines: list[LineItem] = []
    for item in items:
        try:
            price = Decimal(str(item.get("price", 0)))
        except InvalidOperation:
            price = Decimal("0")
        amount = _to_try(price, str(item.get("currency", "TL")), eur_rate, usd_rate)
        lines.append(LineItem(str(item["name"]).strip(), amount if amount is not None else Decimal("0.00")))

    difference = money(total - sum((line.amount for line in lines), Decimal("0.00")))
    if difference and abs(difference) <= ROUNDING_TOLERANCE_PER_ITEM * len(lines):
        last = lines[-1]
        lines[-1] = LineItem(last.name, money(last.amount + difference))
    elif difference:
        lines.append(LineItem("Fiyat düzeltmesi", difference, is_adjustment=True))
    return lines


def line_items(wo: WorkOrder) -> list[LineItem]:
    """Aparey ve ekstra kalemlerini tek, sıralı liste olarak döndürür."""
    if wo.line_items_json:
        try:
            return [
                LineItem(row["name"], money(row["amount"]), bool(row.get("is_adjustment")))
                for row in json.loads(wo.line_items_json)
            ]
        except (ValueError, TypeError, KeyError, InvalidOperation):
            pass
    apparatus = _catalog_items(wo.apparatus_type)
    extras = _catalog_items(wo.extra_addons)
    catalog = (apparatus or []) + (extras or [])
    uses_eur = any(item.get("currency") == "EUR" for item in catalog)
    uses_usd = any(item.get("currency") == "USD" for item in catalog)
    saved_eur = wo.eur_rate_applied or wo.exchange_rate_applied
    eur_rate = Decimal(saved_eur) if uses_eur and saved_eur else None
    usd_rate = _usd_rate_for(wo, uses_eur) if uses_usd else None

    if wo.is_remake and not wo.total_price:
        return [LineItem(name, Decimal("0.00")) for name in wo.apparatus_names + wo.extra_names] or [
            LineItem("Tamir / garanti", Decimal("0.00"))
        ]

    lines: list[LineItem] = []
    for items, raw, total, fallback in (
        (apparatus, wo.apparatus_type, money(wo.apparatus_price), "İşlem"),
        (extras, wo.extra_addons, money(wo.extra_price), "Diğer işlem"),
    ):
        if items:
            lines.extend(_group_lines(items, total, eur_rate, usd_rate))
        elif items is None:  # düz metin (eski kayıt veya Excel aktarımı)
            names = WorkOrder._item_names(raw)
            if names or total:
                lines.append(LineItem(", ".join(names) or fallback, total))
        elif total:
            lines.append(LineItem(fallback, total))
    # Düzeltme satırları kalemlerin arasına değil, listenin sonuna yazılır.
    return [line for line in lines if not line.is_adjustment] + [line for line in lines if line.is_adjustment]


def capture_pricing(wo: WorkOrder, form_data: dict | None = None) -> None:
    """Freeze applied rates and the displayed TRY lines without repricing totals."""
    from dataclasses import asdict
    from app.services.exchange_service import get_rate_for_date
    from app.services.validation_service import parse_decimal

    form_data = form_data or {}
    catalog = (_catalog_items(wo.apparatus_type) or []) + (_catalog_items(wo.extra_addons) or [])
    uses_eur = any(item.get("currency") == "EUR" for item in catalog)
    uses_usd = any(item.get("currency") == "USD" for item in catalog)
    historical = get_rate_for_date(wo.work_date)
    eur = parse_decimal(form_data.get("eur_rate_applied", ""), scale="0.0001")
    usd = parse_decimal(form_data.get("usd_rate_applied", ""), scale="0.0001")
    for key, rate in (("eur_rate_applied", eur), ("usd_rate_applied", usd)):
        if form_data.get(key) and (rate is None or rate <= 0):
            raise ValueError("Uygulanan döviz kuru pozitif bir sayı olmalıdır.")
    wo.eur_rate_applied = (
        eur or (wo.exchange_rate_applied if uses_eur else None) or (historical.eur_to_try if historical else None)
    )
    wo.usd_rate_applied = (
        usd
        or (wo.exchange_rate_applied if uses_usd and not uses_eur else None)
        or (historical.usd_to_try if historical else None)
    )
    if form_data and ((uses_eur and not wo.eur_rate_applied) or (uses_usd and not wo.usd_rate_applied)):
        raise ValueError("Bu tarih için gerekli döviz kuru bulunamadı; kuru tamamlayın.")
    wo.line_items_json = None
    wo.line_items_json = json.dumps([asdict(line) for line in line_items(wo)], ensure_ascii=False, default=str)
