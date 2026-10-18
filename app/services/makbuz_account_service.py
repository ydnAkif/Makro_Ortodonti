from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.extensions import db
from app.models.models import Makbuz, MakbuzPayment, Party, PartyPayment, Receipt, money
from app.constants import MONTH_NAMES
from app.services.formatting import format_tl


@dataclass(frozen=True)
class OpenPeriod:
    makbuz: Makbuz
    period_label: str
    original_total: Decimal
    collected: Decimal
    outstanding: Decimal


@dataclass(frozen=True)
class AccountStatement:
    previous_periods: list[OpenPeriod]
    previous_balance: Decimal
    party_previous_balance: Decimal
    carried_over_balance: Decimal
    current_work_subtotal: Decimal
    current_vat_amount: Decimal
    current_month_total: Decimal
    current_collected: Decimal
    current_outstanding: Decimal
    total_due: Decimal


def open_periods_before(makbuz: Makbuz) -> list[OpenPeriod]:
    rows = (
        db.session.execute(
            db.select(Makbuz)
            .where(
                Makbuz.party_id == makbuz.party_id,
                (Makbuz.year * 100 + Makbuz.month) < (makbuz.year * 100 + makbuz.month),
            )
            .order_by(Makbuz.year, Makbuz.month)
        )
        .scalars()
        .all()
    )

    return [
        OpenPeriod(
            makbuz=row,
            period_label=f"{MONTH_NAMES[row.month]} {row.year}",
            original_total=money(row.grand_total),
            collected=row.collected_amount,
            outstanding=row.outstanding_amount,
        )
        for row in rows
        if row.affects_balance and row.outstanding_amount > 0
    ]


def account_statement(makbuz: Makbuz) -> AccountStatement:
    previous_periods = open_periods_before(makbuz)
    previous_balance = money(sum((row.outstanding for row in previous_periods), Decimal("0.00")))
    party_previous_balance = money(makbuz.party.previous_balance_outstanding if makbuz.party else Decimal("0.00"))
    carried_over_balance = money(previous_balance + party_previous_balance)

    current_work_subtotal = money(makbuz.subtotal)
    current_vat_amount = money(makbuz.vat_amount)
    current_month_total = money(makbuz.grand_total)
    current_collected = makbuz.collected_amount
    current_outstanding = makbuz.outstanding_amount
    total_due = money(carried_over_balance + current_outstanding)

    return AccountStatement(
        previous_periods=previous_periods,
        previous_balance=previous_balance,
        party_previous_balance=party_previous_balance,
        carried_over_balance=carried_over_balance,
        current_work_subtotal=current_work_subtotal,
        current_vat_amount=current_vat_amount,
        current_month_total=current_month_total,
        current_collected=current_collected,
        current_outstanding=current_outstanding,
        total_due=total_due,
    )


def next_receipt_no(year: int) -> str:
    """Yıl bazlı ardışık fiş numarası: TF-2026-00001."""
    prefix = f"TF-{year}-"
    last = db.session.execute(
        db.select(Receipt.receipt_no)
        .where(Receipt.receipt_no.like(f"{prefix}%"))
        .order_by(Receipt.receipt_no.desc())
        .limit(1)
    ).scalar_one_or_none()
    number = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{number:05d}"


def _new_receipt(
    party_id: int,
    *,
    payment_date: date,
    amount: Decimal,
    method: str,
    reference: str | None,
    notes: str | None,
    created_by_id: int | None,
) -> Receipt:
    receipt = Receipt(
        receipt_no=next_receipt_no(payment_date.year),
        party_id=party_id,
        payment_date=payment_date,
        amount=amount,
        method=method,
        reference=reference,
        notes=notes,
        created_by_id=created_by_id,
    )
    db.session.add(receipt)
    db.session.flush()
    return receipt


def record_payment(
    makbuz: Makbuz,
    *,
    payment_date: date,
    amount: Decimal,
    method: str,
    reference: str | None = None,
    notes: str | None = None,
    created_by_id: int | None = None,
) -> Receipt:
    """Bir tahsilatı fişe bağlayarak kaydet.

    Tutar önce seçilen dönemin açık bakiyesine, artan kısım eskiden yeniye
    açık dönemlere, en son açılış borcuna dağıtılır. Bütün parçalar aynı
    fişe bağlanır.
    """
    amount = money(amount)
    if amount <= 0:
        raise ValueError("Geçerli bir ödeme tutarı girin.")

    statement = account_statement(makbuz)
    limit = statement.total_due
    if amount > limit:
        raise ValueError(f"Ödeme kalan {format_tl(limit)} bakiyeyi aşamaz.")

    receipt = _new_receipt(
        makbuz.party_id,
        payment_date=payment_date,
        amount=amount,
        method=method,
        reference=reference,
        notes=notes,
        created_by_id=created_by_id,
    )

    remaining = amount
    targets = [makbuz] + [period.makbuz for period in statement.previous_periods]
    for target in targets:
        if remaining <= 0:
            break
        share = min(remaining, target.outstanding_amount)
        if share <= 0:
            continue
        db.session.add(
            MakbuzPayment(
                makbuz=target,
                receipt=receipt,
                payment_date=payment_date,
                amount=share,
                method=method,
                reference=reference,
                notes=notes
                if target is makbuz
                else f"{receipt.receipt_no} · {makbuz.year}-{makbuz.month:02d} tahsilatından aktarım",
            )
        )
        db.session.flush()
        sync_makbuz_collection(target)
        remaining -= share

    if remaining > 0 and makbuz.party:
        share = min(remaining, makbuz.party.previous_balance_outstanding)
        if share > 0:
            party_payment = PartyPayment(
                party_id=makbuz.party.id,
                receipt=receipt,
                payment_date=payment_date,
                amount=share,
                method=method,
                reference=reference,
                notes=f"{receipt.receipt_no} · devreden borç",
            )
            db.session.add(party_payment)
            makbuz.party.previous_balance_payments.append(party_payment)
            db.session.flush()
            remaining -= share

    if remaining > 0:  # pragma: no cover - limit kontrolü bunu engeller
        raise ValueError("Ödeme dağıtılamadı.")
    return receipt


def record_opening_balance_payment(
    party: Party,
    *,
    payment_date: date,
    amount: Decimal,
    method: str,
    reference: str | None = None,
    notes: str | None = None,
    created_by_id: int | None = None,
) -> Receipt:
    """Yalnızca açılış (devreden) borcuna uygulanan tahsilat."""
    amount = money(amount)
    if amount <= 0:
        raise ValueError("Geçerli bir ödeme tutarı girin.")
    outstanding = party.previous_balance_outstanding
    if amount > outstanding:
        raise ValueError(f"Ödeme {format_tl(outstanding)} devreden borcu aşamaz.")
    receipt = _new_receipt(
        party.id,
        payment_date=payment_date,
        amount=amount,
        method=method,
        reference=reference,
        notes=notes,
        created_by_id=created_by_id,
    )
    payment = PartyPayment(
        party_id=party.id,
        receipt=receipt,
        payment_date=payment_date,
        amount=amount,
        method=method,
        reference=reference,
        notes=notes,
    )
    db.session.add(payment)
    party.previous_balance_payments.append(payment)
    db.session.flush()
    return receipt


def _payment_anchor(party: Party) -> Makbuz | None:
    """Doktor bazındaki tahsilatın uygulandığı en yeni dönem özeti."""
    rows = (
        db.session.execute(
            db.select(Makbuz).where(Makbuz.party_id == party.id).order_by(Makbuz.year.desc(), Makbuz.month.desc())
        )
        .scalars()
        .all()
    )
    return next((row for row in rows if row.affects_balance), None)


def party_open_accounts(party: Party) -> list[dict]:
    """Tahsilatın dağıtılacağı açık hesaplar, record_party_payment ile aynı sırada.

    En yeni dönem, ardından eskiden yeniye diğer açık dönemler, en son açılış borcu.
    """
    accounts: list[dict] = []
    anchor = _payment_anchor(party)
    if anchor is not None:
        if anchor.outstanding_amount > 0:
            accounts.append(
                {"label": f"{MONTH_NAMES[anchor.month]} {anchor.year}", "outstanding": anchor.outstanding_amount}
            )
        accounts += [
            {"label": period.period_label, "outstanding": period.outstanding} for period in open_periods_before(anchor)
        ]
    opening = money(party.previous_balance_outstanding)
    if opening > 0:
        accounts.append({"label": "Devreden (açılış) borcu", "outstanding": opening})
    return accounts


def allocate(accounts: list[dict], amount: Decimal) -> list[dict]:
    """Tutarın açık hesaplara nasıl dağılacağını hesaplar (kayıt yazmaz)."""
    remaining = money(amount)
    plan = []
    for account in accounts:
        if remaining <= 0:
            break
        share = min(remaining, account["outstanding"])
        plan.append({"label": account["label"], "amount": share, "closes": share >= account["outstanding"]})
        remaining -= share
    return plan


def record_party_payment(
    party: Party,
    *,
    payment_date: date,
    amount: Decimal,
    method: str,
    reference: str | None = None,
    notes: str | None = None,
    created_by_id: int | None = None,
) -> Receipt:
    """Doktorun toplam bakiyesine tahsilat: dönem seçmeden, tek fişle dağıtır."""
    anchor = _payment_anchor(party)
    kwargs = dict(
        payment_date=payment_date,
        amount=amount,
        method=method,
        reference=reference,
        notes=notes,
        created_by_id=created_by_id,
    )
    if anchor is None:
        return record_opening_balance_payment(party, **kwargs)  # type: ignore[arg-type]
    return record_payment(anchor, **kwargs)  # type: ignore[arg-type]


def void_receipt(receipt: Receipt) -> list[Makbuz]:
    """Fişi bütün parçalarıyla birlikte geri al; etkilenen özetleri döndür."""
    affected: list[Makbuz] = []
    for entry in list(receipt.makbuz_entries):
        makbuz = entry.makbuz
        makbuz.payment_entries.remove(entry)
        db.session.delete(entry)
        if makbuz not in affected:
            affected.append(makbuz)
    for party_entry in list(receipt.party_entries):
        party_entry.party.previous_balance_payments.remove(party_entry)
        db.session.delete(party_entry)
    db.session.flush()
    for makbuz in affected:
        sync_makbuz_collection(makbuz)
    db.session.delete(receipt)
    db.session.flush()
    return affected


def sync_makbuz_collection(makbuz: Makbuz) -> None:
    total = money(sum((entry.amount for entry in makbuz.payment_entries), Decimal("0.00")))
    latest = max(makbuz.payment_entries, key=lambda entry: (entry.payment_date, entry.id or 0), default=None)

    makbuz.paid_amount = total if total > 0 else None
    makbuz.paid_at = latest.payment_date if latest else None
    makbuz.payment_method = latest.method if latest else None
    makbuz.payment_reference = latest.reference if latest else None
    makbuz.status = (
        Makbuz.STATUS_PAID
        if total >= makbuz.grand_total and makbuz.grand_total > 0
        else Makbuz.STATUS_SENT
        if makbuz.sent_at
        else Makbuz.STATUS_DRAFT
    )


def party_balance(party: Party) -> Decimal:
    """Doktorun bütün dönemlerdeki açık bakiyesi (özetler + açılış borcu)."""
    makbuzlar = db.session.execute(db.select(Makbuz).where(Makbuz.party_id == party.id)).scalars().all()
    return money(
        sum((m.outstanding_amount for m in makbuzlar if m.affects_balance), Decimal("0.00"))
        + party.previous_balance_outstanding
    )


def balances_for(party_ids: list[int]) -> dict[int, Decimal]:
    """Doktor bakiyeleri tek SQL sorgusunda; dönem başına sıfır alt sınırı korunur.

    Gerçek ödeme satırları varsa eski paid_amount kullanılmaz. Her dönem ve
    açılış borcu ayrı ayrı sınırlandığından fazla ödeme başka dönemi azaltmaz.
    Sütun sorgusudur: ORM ilişkileri ve iş emirleri yüklenmez.
    """
    from sqlalchemy import case, func

    ids = list(set(party_ids))
    if not ids:
        return {}
    payments = (
        db.select(MakbuzPayment.makbuz_id, func.sum(MakbuzPayment.amount).label("paid"))
        .group_by(MakbuzPayment.makbuz_id)
        .subquery()
    )
    remaining = Makbuz.grand_total - func.coalesce(payments.c.paid, Makbuz.paid_amount, 0)
    periods = (
        db.select(Makbuz.party_id, func.sum(case((remaining > 0, remaining), else_=0)).label("balance"))
        .outerjoin(payments, payments.c.makbuz_id == Makbuz.id)
        .where(Makbuz.party_id.in_(ids))
        .group_by(Makbuz.party_id)
        .subquery()
    )
    openings = (
        db.select(PartyPayment.party_id, func.sum(PartyPayment.amount).label("paid"))
        .where(PartyPayment.party_id.in_(ids))
        .group_by(PartyPayment.party_id)
        .subquery()
    )
    opening = Party.previous_balance - func.coalesce(openings.c.paid, 0)
    query = (
        db.select(Party.id, (func.coalesce(periods.c.balance, 0) + case((opening > 0, opening), else_=0)))
        .outerjoin(periods, periods.c.party_id == Party.id)
        .outerjoin(openings, openings.c.party_id == Party.id)
        .where(Party.id.in_(ids))
    )
    return {party_id: money(balance) for party_id, balance in db.session.execute(query)}
