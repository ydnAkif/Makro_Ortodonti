"""Nakit akışı panosu: tahsilat geçmişi, hedef, alacak yaşlandırması ve tahmin.

Tahmin modeli açıklanabilir olsun diye basit tutulur. Kapanmış eski dönemlerin
gerçek tahsilat geçmişinden, her yaş diliminde (ay sonundan itibaren 0–30,
31–60, 61–90, 90+ gün) açık bakiyenin ne kadarının sonraki 30 gün içinde
tahsil edildiği ölçülür. Bugünkü açık bakiyeler bu oranlarla çarpılarak
önümüzdeki 30 günün beklenen tahsilatı bulunur. Yeterli geçmiş yoksa
varsayılan oranlar kullanılır ve ekranda bu belirtilir.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.constants import MONTH_NAMES
from app.extensions import db
from app.models.models import Makbuz, MakbuzPayment, Party, PartyPayment, PartyType, Receipt, Settings, money

BUCKETS = (("0–30 gün", 0, 30), ("31–60 gün", 31, 60), ("61–90 gün", 61, 90), ("90+ gün", 91, None))
DEFAULT_RATES = (Decimal("0.55"), Decimal("0.35"), Decimal("0.20"), Decimal("0.08"))
MIN_HISTORY_BASE = Decimal("1000.00")
TARGET_KEY = "monthly_collection_target"


@dataclass
class MonthPoint:
    year: int
    month: int
    label: str
    collected: Decimal


@dataclass
class AgingBucket:
    label: str
    outstanding: Decimal
    rate: Decimal
    expected: Decimal
    doctor_count: int


@dataclass
class Debtor:
    party: Party
    balance: Decimal
    oldest_days: int | None


@dataclass
class Cashflow:
    months: list[MonthPoint]
    this_month: Decimal
    same_month_last_year: Decimal
    run_rate: Decimal
    target: Decimal | None
    target_progress: int | None
    open_total: Decimal
    buckets: list[AgingBucket]
    opening_debt: AgingBucket
    expected_30: Decimal
    rates_from_history: bool
    debtors: list[Debtor]
    # İlk 10 borçluyla sınırlı değil: bütün aktif doktorlar arasında Ayarlar'daki gün sınırını aşan dönem borcu olanlar.
    overdue_party_ids: list[int] = field(default_factory=list)


def month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _shift(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def _bucket_index(age_days: int) -> int:
    for index, (_label, low, high) in enumerate(BUCKETS):
        if age_days >= low and (high is None or age_days <= high):
            return index
    return 0


def get_target() -> Decimal | None:
    raw = db.session.execute(db.select(Settings.value).where(Settings.key == TARGET_KEY)).scalar_one_or_none()
    try:
        value = money(raw) if raw else None
    except ArithmeticError:
        return None
    return value if value and value > 0 else None


def _collections_by_month(first: date, last: date) -> dict[tuple[int, int], Decimal]:
    totals: dict[tuple[int, int], Decimal] = {}

    def add(day: date, amount: Decimal) -> None:
        key = (day.year, day.month)
        totals[key] = totals.get(key, Decimal("0.00")) + money(amount)

    for receipt in db.session.execute(
        db.select(Receipt).where(
            Receipt.payment_date >= first, Receipt.payment_date <= last, Receipt.voided_at.is_(None)
        )
    ).scalars():
        add(receipt.payment_date, receipt.amount)
    # Fiş öncesi (eski) hareketler
    for entry in db.session.execute(
        db.select(MakbuzPayment).where(
            MakbuzPayment.receipt_id.is_(None), MakbuzPayment.payment_date >= first, MakbuzPayment.payment_date <= last
        )
    ).scalars():
        add(entry.payment_date, entry.amount)
    for party_entry in db.session.execute(
        db.select(PartyPayment).where(
            PartyPayment.receipt_id.is_(None), PartyPayment.payment_date >= first, PartyPayment.payment_date <= last
        )
    ).scalars():
        add(party_entry.payment_date, party_entry.amount)
    return totals


def historical_rates(makbuzlar: list[Makbuz], today: date) -> tuple[tuple[Decimal, ...], bool]:
    """Her yaş diliminin başındaki açık tutarın sonraki 30 günde tahsil oranı."""
    base = [Decimal("0.00")] * len(BUCKETS)
    collected = [Decimal("0.00")] * len(BUCKETS)
    window_starts = (0, 31, 61, 91)
    for m in makbuzlar:
        if m.grand_total <= 0:
            continue
        end = month_end(m.year, m.month)
        payments = sorted((e.payment_date, e.amount) for e in m.payment_entries)
        for index, start_offset in enumerate(window_starts):
            window_start = end + timedelta(days=start_offset)
            window_end = window_start + timedelta(days=30)
            if window_end > today:
                break  # bu pencere henüz tamamlanmadı
            paid_before = sum((amt for day, amt in payments if day < window_start), Decimal("0.00"))
            open_at_start = m.grand_total - paid_before
            if open_at_start <= 0:
                break
            paid_in = sum((amt for day, amt in payments if window_start <= day < window_end), Decimal("0.00"))
            base[index] += open_at_start
            collected[index] += min(paid_in, open_at_start)
    if all(value >= MIN_HISTORY_BASE for value in base):
        return tuple((collected[i] / base[i]).quantize(Decimal("0.01")) for i in range(len(BUCKETS))), True
    return DEFAULT_RATES, False


def build_cashflow(today: date | None = None) -> Cashflow:
    today = today or date.today()

    first_year, first_month = _shift(today.year, today.month, -12)
    totals = _collections_by_month(date(first_year, first_month, 1), today)
    months = []
    for delta in range(-11, 1):
        year, month = _shift(today.year, today.month, delta)
        months.append(
            MonthPoint(
                year, month, f"{MONTH_NAMES[month][:3]} {str(year)[2:]}", totals.get((year, month), Decimal("0.00"))
            )
        )
    this_month = totals.get((today.year, today.month), Decimal("0.00"))
    same_month_last_year = totals.get((today.year - 1, today.month), Decimal("0.00"))
    run_rate = money(sum((point.collected for point in months[-4:-1]), Decimal("0.00")) / 3)

    target = get_target()
    target_progress = int(min(this_month / target * 100, Decimal("999"))) if target else None

    parties = (
        db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True)))
        .scalars()
        .all()
    )
    party_ids = [p.id for p in parties]
    makbuzlar = (
        db.session.execute(db.select(Makbuz).where(Makbuz.party_id.in_(party_ids))).scalars().all() if party_ids else []
    )
    rates, from_history = historical_rates(list(makbuzlar), today)

    bucket_totals = [Decimal("0.00")] * len(BUCKETS)
    bucket_doctors: list[set[int]] = [set() for _ in BUCKETS]
    oldest: dict[int, int] = {}
    balances: dict[int, Decimal] = {p.id: p.previous_balance_outstanding for p in parties}
    for m in makbuzlar:
        outstanding = m.outstanding_amount
        if outstanding <= 0:
            continue
        age = max((today - month_end(m.year, m.month)).days, 0)
        index = _bucket_index(age)
        bucket_totals[index] += outstanding
        bucket_doctors[index].add(m.party_id)
        balances[m.party_id] = balances.get(m.party_id, Decimal("0.00")) + outstanding
        oldest[m.party_id] = max(oldest.get(m.party_id, 0), age)

    buckets = [
        AgingBucket(
            label, money(bucket_totals[i]), rates[i], money(bucket_totals[i] * rates[i]), len(bucket_doctors[i])
        )
        for i, (label, _low, _high) in enumerate(BUCKETS)
    ]
    opening_total = money(sum((p.previous_balance_outstanding for p in parties), Decimal("0.00")))
    opening = AgingBucket(
        "Açılış borcu",
        opening_total,
        rates[-1],
        money(opening_total * rates[-1]),
        sum(1 for p in parties if p.previous_balance_outstanding > 0),
    )
    open_total = money(sum((b.outstanding for b in buckets), Decimal("0.00")) + opening_total)
    expected_30 = money(sum((b.expected for b in buckets), Decimal("0.00")) + opening.expected)

    by_id = {p.id: p for p in parties}
    debtors = sorted(
        (
            Debtor(by_id[pid], money(balance), oldest.get(pid))
            for pid, balance in balances.items()
            if balance > 0 and pid in by_id
        ),
        key=lambda d: d.balance,
        reverse=True,
    )[:10]

    from app.services.settings_service import get_int_setting

    overdue_days = get_int_setting("overdue_alert_days")
    return Cashflow(
        months=months,
        this_month=money(this_month),
        same_month_last_year=money(same_month_last_year),
        run_rate=run_rate,
        target=target,
        target_progress=target_progress,
        open_total=open_total,
        buckets=buckets,
        opening_debt=opening,
        expected_30=expected_30,
        rates_from_history=from_history,
        debtors=debtors,
        overdue_party_ids=sorted(pid for pid, age in oldest.items() if age > overdue_days),
    )
