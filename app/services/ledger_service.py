"""Doktor cari ekstresi: tarih sıralı borç/alacak hareketleri ve yürüyen bakiye.

Borç tarafı iş emirleri ve aylık özetin KDV'sidir (KDV yalnızca o ayın işine
uygulanır, ayın son günü tarihli tek satırdır). Alacak tarafı tahsilat
fişleridir; bölünmüş bir ödeme ekstrede tek satır görünür. Açılış (devreden)
borcu dönem başından önceki bakiyeye dahildir.

Kapanış bakiyesi, `makbuz_account_service.party_balance` ile aynı sonucu verir.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.constants import MONTH_NAMES
from app.extensions import db
from app.models.models import Makbuz, MakbuzPayment, Party, PartyPayment, WorkOrder, money
from app.services.formatting import format_tl

PRESETS = {
    "month": "Bu ay",
    "quarter": "Son 3 ay",
    "year": "Bu yıl",
    "all": "Tüm hareketler",
}


@dataclass
class LedgerLine:
    date: date
    kind: str  # work | vat | payment
    description: str
    debit: Decimal = Decimal("0.00")
    credit: Decimal = Decimal("0.00")
    balance: Decimal = Decimal("0.00")
    receipt_id: int | None = None
    sort_key: tuple = field(default=(), repr=False)


@dataclass
class Ledger:
    party: Party
    start: date
    end: date
    opening_balance: Decimal
    lines: list[LedgerLine]
    total_debit: Decimal
    total_credit: Decimal
    closing_balance: Decimal


def resolve_range(preset: str | None, start: date | None, end: date | None, today: date) -> tuple[date, date, str]:
    if start and end and start <= end:
        return start, end, "custom"
    preset = preset if preset in PRESETS else "year"
    if preset == "month":
        return today.replace(day=1), today, preset
    if preset == "quarter":
        month = today.month - 2
        year = today.year
        if month < 1:
            month += 12
            year -= 1
        return date(year, month, 1), today, preset
    if preset == "all":
        return date(2000, 1, 1), today, preset
    return date(today.year, 1, 1), today, preset


def _work_label(wo: WorkOrder) -> str:
    items = ", ".join(wo.apparatus_names + wo.extra_names) or "İş emri"
    prefix = "Tamir/garanti · " if wo.is_remake else ""
    return f"{prefix}{wo.patient_name} — {items}"


def _all_lines(party: Party) -> list[LedgerLine]:
    lines: list[LedgerLine] = []
    work_orders = db.session.execute(db.select(WorkOrder).where(WorkOrder.party_id == party.id)).scalars().all()
    for wo in work_orders:
        if wo.total_price:
            lines.append(
                LedgerLine(
                    wo.work_date,
                    "work",
                    _work_label(wo),
                    debit=money(wo.total_price),
                    sort_key=(wo.work_date, 0, wo.id),
                )
            )

    # KDV satırı ayın son iş emri tarihine yazılır; ay sonuna yazılırsa ayın
    # ortasında biten bir aralık (ör. "Bu yıl" = bugüne kadar) tahsilatı gösterip
    # KDV'yi göstermez ve doktor alacaklı görünür.
    last_work_date: dict[tuple[int, int], date] = {}
    for wo in work_orders:
        key = (wo.work_date.year, wo.work_date.month)
        if key not in last_work_date or wo.work_date > last_work_date[key]:
            last_work_date[key] = wo.work_date

    makbuzlar = db.session.execute(db.select(Makbuz).where(Makbuz.party_id == party.id)).scalars().all()
    for m in makbuzlar:
        if m.vat_amount and m.vat_amount > 0:
            vat_date = last_work_date.get(
                (m.year, m.month), date(m.year, m.month, calendar.monthrange(m.year, m.month)[1])
            )
            lines.append(
                LedgerLine(
                    vat_date,
                    "vat",
                    f"{MONTH_NAMES[m.month]} {m.year} KDV (%{m.vat_rate:.0f})",
                    debit=money(m.vat_amount),
                    sort_key=(vat_date, 1, m.id),
                )
            )

    seen_receipts: set[int] = set()
    payments: list[MakbuzPayment | PartyPayment] = []
    payments += (
        db.session.execute(db.select(MakbuzPayment).join(Makbuz).where(Makbuz.party_id == party.id)).scalars().all()
    )
    payments += db.session.execute(db.select(PartyPayment).where(PartyPayment.party_id == party.id)).scalars().all()
    for payment in payments:
        receipt = payment.receipt
        if receipt is not None:
            if receipt.id in seen_receipts:
                continue
            seen_receipts.add(receipt.id)
            lines.append(
                LedgerLine(
                    receipt.payment_date,
                    "payment",
                    f"Ödeme {receipt.receipt_no}" + (f" · {receipt.reference}" if receipt.reference else ""),
                    credit=money(receipt.amount),
                    receipt_id=receipt.id,
                    sort_key=(receipt.payment_date, 2, receipt.id),
                )
            )
        else:
            lines.append(
                LedgerLine(
                    payment.payment_date,
                    "payment",
                    "Ödeme" + (f" · {payment.reference}" if payment.reference else ""),
                    credit=money(payment.amount),
                    sort_key=(payment.payment_date, 3, payment.id),
                )
            )
    lines.sort(key=lambda line: line.sort_key)
    return lines


def build_ledger(party: Party, start: date, end: date) -> Ledger:
    opening = money(party.previous_balance or Decimal("0.00"))
    in_range: list[LedgerLine] = []
    for line in _all_lines(party):
        if line.date < start:
            opening += line.debit - line.credit
        elif line.date <= end:
            in_range.append(line)

    balance = money(opening)
    for line in in_range:
        balance = money(balance + line.debit - line.credit)
        line.balance = balance

    return Ledger(
        party=party,
        start=start,
        end=end,
        opening_balance=money(opening),
        lines=in_range,
        total_debit=money(sum((line.debit for line in in_range), Decimal("0.00"))),
        total_credit=money(sum((line.credit for line in in_range), Decimal("0.00"))),
        closing_balance=balance,
    )


def ledger_caption(ledger: Ledger) -> str:
    return (
        f"Sayın {ledger.party.name}, {ledger.start.strftime('%d.%m.%Y')}–{ledger.end.strftime('%d.%m.%Y')} "
        f"dönemine ait cari hesap ekstreniz ektedir. Güncel bakiye: {format_tl(ledger.closing_balance)}. "
        "Bu belge bilgilendirme amaçlıdır; resmi fatura değildir."
    )
