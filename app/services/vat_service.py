"""Use the period's saved VAT policy for history and row displays."""

from decimal import Decimal
from flask import g, has_request_context
from sqlalchemy import case, extract, func
from app.constants import VAT_RATE
from app.extensions import db
from app.models.models import Makbuz, Party, WorkOrder, money


def work_order_vat(wo: WorkOrder) -> Decimal:
    cache = getattr(g, "period_vat_rates", None) if has_request_context() else None
    if cache is None:
        cache = {}
        if has_request_context():
            g.period_vat_rates = cache
    key = (wo.party_id, wo.work_date.year, wo.work_date.month)
    if key not in cache:
        summary = db.session.execute(
            db.select(Makbuz.vat_applied, Makbuz.vat_rate).where(
                Makbuz.party_id == wo.party_id, Makbuz.year == key[1], Makbuz.month == key[2]
            )
        ).first()
        cache[key] = (
            (summary.vat_rate if summary.vat_applied else Decimal("0"))
            if summary
            else (VAT_RATE if wo.party and wo.party.applies_kdv else Decimal("0"))
        )
    return money(wo.total_price * cache[key] / Decimal("100"))


def vat_sql():
    saved_rate = (
        db.select(case((Makbuz.vat_applied.is_(True), Makbuz.vat_rate), else_=0))
        .where(
            Makbuz.party_id == WorkOrder.party_id,
            Makbuz.year == extract("year", WorkOrder.work_date),
            Makbuz.month == extract("month", WorkOrder.work_date),
        )
        .correlate(WorkOrder)
        .scalar_subquery()
    )
    rate = func.coalesce(saved_rate, case((Party.applies_kdv.is_(True), VAT_RATE), else_=0))
    return func.round(WorkOrder.total_price * rate / 100, 2)
