"""Ay kapanışı: ayın 1'inde yapılacakların tek bakışta durumu.

Özetler → kontrol → WhatsApp gönderimi → başarısızları yeniden deneme.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.constants import VAT_RATE
from app.extensions import db
from app.models.models import Makbuz, MakbuzSendLog, Party, PartyType, WorkOrder, money
from app.services.formatting import format_tl

# Bir ayın tutarı son üç ayın ortalamasının bu katını aşarsa göndermeden önce bakılır.
UNUSUAL_FACTOR = Decimal("2")


@dataclass
class CloseRow:
    makbuz: Makbuz
    party: Party
    issues: list[str] = field(default_factory=list)
    last_error: str | None = None

    @property
    def sendable(self) -> bool:
        return self.makbuz.status == Makbuz.STATUS_DRAFT and bool(self.party.phone)


@dataclass
class MonthClose:
    year: int
    month: int
    rows: list[CloseRow]
    missing: list[Party]

    @property
    def drafts(self) -> list[CloseRow]:
        return [row for row in self.rows if row.sendable]

    @property
    def flagged(self) -> list[CloseRow]:
        return [row for row in self.rows if row.issues]

    @property
    def failed(self) -> list[CloseRow]:
        return [row for row in self.rows if row.last_error and row.sendable]

    @property
    def sent_count(self) -> int:
        return sum(1 for row in self.rows if row.makbuz.status != Makbuz.STATUS_DRAFT)

    @property
    def total(self) -> Decimal:
        return money(sum((row.makbuz.grand_total for row in self.rows), Decimal("0.00")))


def _period_bounds(year: int, month: int):
    from datetime import date

    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    return start, end


def _previous_periods(year: int, month: int, count: int = 3) -> list[tuple[int, int]]:
    periods = []
    for _ in range(count):
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
        periods.append((year, month))
    return periods


def month_close(year: int, month: int) -> MonthClose:
    start, end = _period_bounds(year, month)
    active_dentists = Party.party_type == PartyType.DENTIST, Party.is_active.is_(True)

    makbuzlar = (
        db.session.execute(
            db.select(Makbuz)
            .join(Party, Makbuz.party_id == Party.id)
            .where(Makbuz.year == year, Makbuz.month == month, *active_dentists)
        )
        .scalars()
        .all()
    )
    by_party = {m.party_id: m for m in makbuzlar}

    worked_ids = set(
        db.session.execute(
            db.select(WorkOrder.party_id)
            .join(Party, WorkOrder.party_id == Party.id)
            .where(WorkOrder.work_date >= start, WorkOrder.work_date < end, *active_dentists)
            .distinct()
        )
        .scalars()
        .all()
    )
    missing = [party for pid in sorted(worked_ids - set(by_party)) if (party := db.session.get(Party, pid))]

    history: dict[int, list[Decimal]] = {}
    previous = _previous_periods(year, month)
    if makbuzlar:
        for old in db.session.execute(
            db.select(Makbuz).where(
                Makbuz.party_id.in_(list(by_party)),
                db.or_(*[db.and_(Makbuz.year == y, Makbuz.month == m) for y, m in previous]),
            )
        ).scalars():
            history.setdefault(old.party_id, []).append(money(old.grand_total))

    errors: dict[int, str] = {}
    if makbuzlar:
        logs = db.session.execute(
            db.select(MakbuzSendLog)
            .where(MakbuzSendLog.makbuz_id.in_([m.id for m in makbuzlar]))
            .order_by(MakbuzSendLog.created_at, MakbuzSendLog.id)
        ).scalars()
        for log in logs:
            if log.makbuz_id is None:
                continue
            if log.success:
                errors.pop(log.makbuz_id, None)
            else:
                errors[log.makbuz_id] = log.message or "Gönderilemedi."

    rows = []
    for makbuz in makbuzlar:
        party = makbuz.party
        row = CloseRow(makbuz=makbuz, party=party, last_error=errors.get(makbuz.id))
        if not party.phone:
            row.issues.append("Telefon numarası yok; WhatsApp ile gönderilemez.")
        if makbuz.party_id in worked_ids and makbuz.grand_total <= 0:
            row.issues.append("İş emri var ama tutar ₺0,00 — fiyat girilmemiş olabilir.")
        past = [value for value in history.get(makbuz.party_id, []) if value > 0]
        if past:
            average = money(sum(past, Decimal("0.00")) / len(past))
            if makbuz.grand_total > average * UNUSUAL_FACTOR:
                row.issues.append(f"Tutar son aylardaki ortalamanın ({format_tl(average)}) iki katından fazla.")
        if party.applies_kdv and makbuz.subtotal > 0 and not makbuz.vat_amount:
            row.issues.append(f"Doktor KDV'li ama özette KDV (%{VAT_RATE:.0f}) yok.")
        rows.append(row)

    rows.sort(key=lambda row: (not row.issues, row.party.display_name.casefold()))
    return MonthClose(year=year, month=month, rows=rows, missing=missing)


def generate_missing(year: int, month: int) -> int:
    """İş emri olup özeti olmayan doktorlar için özet üret; üretilen sayıyı döndür."""
    from app.services.makbuz_service import generate_makbuz

    created = 0
    for party in month_close(year, month).missing:
        generate_makbuz(
            party.id,
            year,
            month,
            vat_applied=bool(party.applies_kdv),
            vat_rate=VAT_RATE if party.applies_kdv else Decimal("0.00"),
        )
        created += 1
    db.session.commit()
    return created
