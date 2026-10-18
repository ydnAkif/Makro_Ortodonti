from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import json
from sqlalchemy import case, cast, Integer, func
from sqlalchemy.dialects.sqlite import insert

from app.extensions import db
from app.models.models import Makbuz, MakbuzPayment, Party, PartyPayment, Receipt, ReceiptSequence, money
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
    if not 2000 <= year <= 9999:
        raise ValueError("Fiş yılı geçersiz.")
    prefix = f"TF-{year}-"
    reserved = (
        db.session.scalar(
            db.select(func.max(cast(func.substr(Receipt.receipt_no, 9), Integer))).where(
                Receipt.receipt_no.like(prefix + "%")
            )
        )
        or 0
    )
    initial = insert(ReceiptSequence).values(year=year, last_number=reserved + 1)
    statement = initial.on_conflict_do_update(
        index_elements=["year"],
        set_={
            "last_number": case(
                (ReceiptSequence.last_number < reserved, reserved + 1), else_=ReceiptSequence.last_number + 1
            )
        },
    ).returning(ReceiptSequence.last_number)
    number = db.session.scalar(statement)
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
    oldest_first: bool = False,
) -> Receipt:
    """Bir tahsilatı fişe bağlayarak kaydet; bütün parçalar aynı fişe bağlanır.

    oldest_first=True (doktor bazlı tahsilat): açılış borcu → en eski ay → ... → bu dönem.
    Aksi halde (dönem bazlı eski akış): seçilen dönem → eskiden yeniye aylar → açılış borcu.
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
    # The sequence upsert serializes writers; refresh balances after acquiring it.
    db.session.expire(makbuz, ["payment_entries"])
    if makbuz.party:
        db.session.expire(makbuz.party, ["previous_balance_payments"])
    statement = account_statement(makbuz)
    if amount > statement.total_due:
        raise ValueError("Bakiye başka bir işlemde değişti; tahsilatı yeniden kontrol edin.")

    remaining = amount
    older = [period.makbuz for period in statement.previous_periods]
    # Doktor bazlı tahsilat: önce açılış borcu, sonra en eski aydan yeniye (FIFO).
    # Belirli bir dönem için girilen eski akış: önce o dönem, sonra eski aylar, en son açılış borcu.
    order: list[Makbuz | None] = [None, *older, makbuz] if oldest_first else [makbuz, *older, None]
    for target in order:
        if remaining <= 0:
            break
        if target is None:
            if not makbuz.party:
                continue
            share = min(remaining, makbuz.party.previous_balance_outstanding)
            if share <= 0:
                continue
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
            continue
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
                if target is makbuz or oldest_first
                else f"{receipt.receipt_no} · {makbuz.year}-{makbuz.month:02d} tahsilatından aktarım",
            )
        )
        db.session.flush()
        sync_makbuz_collection(target)
        remaining -= share

    if remaining > 0:  # pragma: no cover - limit kontrolü bunu engeller
        raise ValueError("Ödeme dağıtılamadı.")
    from app.services.einvoice_service import prepare_after_payment

    prepare_after_payment(receipt)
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
    db.session.expire(party, ["previous_balance_payments"])
    if amount > party.previous_balance_outstanding:
        raise ValueError("Devreden borç başka bir işlemde değişti; tahsilatı yeniden kontrol edin.")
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
    from app.services.einvoice_service import prepare_after_payment

    prepare_after_payment(receipt)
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

    Önce açılış (devreden) borcu, sonra en eski aydan en yeniye açık dönemler.
    """
    accounts: list[dict] = []
    opening = money(party.previous_balance_outstanding)
    if opening > 0:
        accounts.append({"label": "Devreden (açılış) borcu", "outstanding": opening})
    anchor = _payment_anchor(party)
    if anchor is not None:
        accounts += [
            {"label": period.period_label, "outstanding": period.outstanding} for period in open_periods_before(anchor)
        ]
        if anchor.outstanding_amount > 0:
            accounts.append(
                {"label": f"{MONTH_NAMES[anchor.month]} {anchor.year}", "outstanding": anchor.outstanding_amount}
            )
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
    request_key: str | None = None,
) -> Receipt:
    """Doktorun toplam bakiyesine tahsilat: dönem seçmeden, tek fişle, en eski borçtan başlayarak dağıtır."""
    if request_key:
        if len(request_key) > 64:
            raise ValueError("Tahsilat işlem anahtarı geçersiz.")
        # Serialize the lookup as well as insertion, including the first receipt.
        db.session.execute(db.update(ReceiptSequence).values(last_number=ReceiptSequence.last_number))
        existing = db.session.scalar(db.select(Receipt).where(Receipt.request_key == request_key))
        if existing:
            if (
                existing.party_id != party.id
                or existing.amount != money(amount)
                or existing.payment_date != payment_date
                or existing.method != method
                or existing.reference != reference
                or existing.notes != notes
                or existing.created_by_id != created_by_id
                or existing.voided_at
            ):
                raise ValueError("Bu işlem anahtarı daha önce farklı veya iptal edilmiş bir tahsilatta kullanıldı.")
            return existing
        db.session.expire(party, ["previous_balance_payments"])
    anchor = _payment_anchor(party)
    kwargs = dict(
        payment_date=payment_date,
        amount=amount,
        method=method,
        reference=reference,
        notes=notes,
        created_by_id=created_by_id,
    )
    receipt = (
        record_opening_balance_payment(party, **kwargs)  # type: ignore[arg-type]
        if anchor is None
        else record_payment(anchor, oldest_first=True, **kwargs)  # type: ignore[arg-type]
    )
    receipt.request_key = request_key
    db.session.flush()
    return receipt


def void_receipt(
    receipt: Receipt, *, actor_id: int | None = None, reason: str = "Kullanıcı tarafından geri alındı"
) -> list[Makbuz]:
    """Fişi bütün parçalarıyla birlikte geri al; etkilenen özetleri döndür."""
    from datetime import datetime

    if receipt.voided_at:
        return []
    affected: list[Makbuz] = []
    receipt.allocations_json = json.dumps(
        [
            {"label": f"{MONTH_NAMES[e.makbuz.month]} {e.makbuz.year} hesap özeti", "amount": str(e.amount)}
            for e in receipt.makbuz_entries
        ]
        + [{"label": "Devreden (açılış) borcu", "amount": str(e.amount)} for e in receipt.party_entries],
        ensure_ascii=False,
    )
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
    receipt.voided_at = datetime.now().astimezone()
    from app.models.models import EInvoiceDocument

    draft = db.session.scalar(db.select(EInvoiceDocument).where(EInvoiceDocument.receipt_id == receipt.id))
    if draft is not None and draft.status == "prepared":
        draft.status = "stale"
    receipt.voided_by_id = actor_id
    receipt.void_reason = reason[:500]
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


def received_between(party_id: int, start: date, end: date) -> Decimal:
    """Dönemde alınan ödemeler (fiş tarihine göre), hangi borca dağıtıldığından bağımsız; iptaller hariç."""
    total = db.session.scalar(
        db.select(func.coalesce(func.sum(Receipt.amount), 0)).where(
            Receipt.party_id == party_id,
            Receipt.voided_at.is_(None),
            Receipt.payment_date >= start,
            Receipt.payment_date <= end,
        )
    )
    return money(total or 0)
