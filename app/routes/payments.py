import logging

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import current_user, login_required
from datetime import date
from decimal import Decimal

logger = logging.getLogger(__name__)

from app.extensions import db
from app.services.validation_service import year_arg
from app.models.models import Party, PartyType, Makbuz, MakbuzPayment, PartyPayment, Receipt, money
from app.authz import permissions_required
from app.services.formatting import format_tl

payments_bp = Blueprint("payments", __name__)

METHOD_LABELS = {
    "cash": "Nakit",
    "card": "Kredi / Banka Kartı",
    "transfer": "Havale / EFT",
    "check": "Çek",
    "other": "Diğer",
}


def _get_payments_overview_data(search: str = "", year: int | None = None, active_tab: str = "pending") -> dict:
    if active_tab not in {"pending", "paid", "summary"}:
        active_tab = "pending"

    doctors_query = db.select(Party).where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True))
    if search:
        from app.services.search_service import tr_contains

        doctors_query = doctors_query.where(
            db.or_(tr_contains(Party.name, search), tr_contains(Party.phone, search), tr_contains(Party.tax_id, search))
        )
    from app.services.search_service import tr_order

    doctors = db.session.execute(doctors_query.order_by(tr_order(Party.name))).scalars().all()
    visible_party_ids = {party.id for party in doctors}

    makbuz_query = db.select(Makbuz).where(Makbuz.party_id.in_(visible_party_ids))
    if year:
        makbuz_query = makbuz_query.where(Makbuz.year == year)
    all_makbuzlar = db.session.execute(makbuz_query).scalars().all()

    by_party: dict[int, list[Makbuz]] = {}
    for m in all_makbuzlar:
        by_party.setdefault(m.party_id, []).append(m)

    party_payment_query = db.select(PartyPayment).where(PartyPayment.party_id.in_(visible_party_ids))
    if year:
        party_payment_query = party_payment_query.where(db.extract("year", PartyPayment.payment_date) == year)
    all_party_payments = db.session.execute(party_payment_query).scalars().all()
    party_payments_by_party: dict[int, list[PartyPayment]] = {}
    for payment in all_party_payments:
        party_payments_by_party.setdefault(payment.party_id, []).append(payment)

    rows = []
    for party in doctors:
        m_list = by_party.get(party.id, [])
        financial_makbuzlar = [m for m in m_list if m.affects_balance]
        billed = money(
            sum(
                (m.grand_total for m in financial_makbuzlar),
                Decimal("0.00"),
            )
        )
        # Tahsil edilen, kasaya giren gerçek hareket toplamıdır. Bir ödeme
        # hem güncel makbuzu hem de devreden borcu kapatabileceği için bunu
        # makbuz tutarıyla sınırlamayız.
        paid = money(
            sum(
                (
                    sum((entry.amount for entry in m.payment_entries), Decimal("0.00"))
                    if m.payment_entries
                    else (m.paid_amount or Decimal("0.00"))
                    for m in m_list
                ),
                Decimal("0.00"),
            )
            + sum(
                (payment.amount for payment in party_payments_by_party.get(party.id, [])),
                Decimal("0.00"),
            )
        )
        prev_bal = party.previous_balance_outstanding
        current_year, current_month = date.today().year, date.today().month
        prior_makbuzlar_outstanding = money(
            sum(
                (
                    m.outstanding_amount
                    for m in financial_makbuzlar
                    if (m.year * 100 + m.month) < (current_year * 100 + current_month)
                ),
                Decimal("0.00"),
            )
        )
        carried_over_balance = money(prior_makbuzlar_outstanding + prev_bal)

        outstanding = money(
            sum(
                (m.outstanding_amount for m in financial_makbuzlar),
                Decimal("0.00"),
            )
            + prev_bal
        )
        rows.append(
            {
                "party": party,
                "billed": billed,
                "paid": paid,
                "previous_balance": prev_bal,
                "carried_over_balance": carried_over_balance,
                "outstanding": outstanding,
                "makbuz_count": len(m_list),
                "open_periods": sorted(
                    (m for m in financial_makbuzlar if m.outstanding_amount > 0), key=lambda m: (m.year, m.month)
                ),
            }
        )

    rows.sort(key=lambda r: r["outstanding"], reverse=True)

    grand_billed = money(sum((r["billed"] for r in rows), Decimal("0.00")))
    grand_paid = money(sum((r["paid"] for r in rows), Decimal("0.00")))
    grand_outstanding = money(sum((r["outstanding"] for r in rows), Decimal("0.00")))

    visible_party_ids = {party.id for party in doctors}
    from app.services.makbuz_account_service import account_statement

    pending_makbuzlar = [
        m for m in all_makbuzlar if m.affects_balance and m.outstanding_amount > 0 and m.party_id in visible_party_ids
    ]
    for m in pending_makbuzlar:
        statement = account_statement(m)
        m._effective_outstanding = statement.total_due
        m._payment_total = (
            money(
                sum(
                    (entry.amount for entry in m.payment_entries),
                    Decimal("0.00"),
                )
            )
            if m.payment_entries
            else money(m.paid_amount or Decimal("0.00"))
        )

    pending_party_ids = {m.party_id for m in pending_makbuzlar}
    for doctor in doctors:
        if doctor.id not in pending_party_ids:
            doc_makbuzlar = [m for m in all_makbuzlar if m.party_id == doctor.id]
            if doc_makbuzlar:
                latest_m = max(doc_makbuzlar, key=lambda m: (m.year, m.month))
                statement = account_statement(latest_m)
                if statement.total_due > 0:
                    latest_m._effective_outstanding = statement.total_due
                    latest_m._payment_total = (
                        money(
                            sum(
                                (entry.amount for entry in latest_m.payment_entries),
                                Decimal("0.00"),
                            )
                        )
                        if latest_m.payment_entries
                        else money(latest_m.paid_amount or Decimal("0.00"))
                    )
                    pending_makbuzlar.append(latest_m)
                    pending_party_ids.add(doctor.id)

    pending_makbuzlar.sort(key=lambda m: (m.year, m.month), reverse=True)
    payment_entries = sorted(
        (entry for m in all_makbuzlar if m.party_id in visible_party_ids for entry in m.payment_entries),
        key=lambda entry: (entry.payment_date, entry.id),
        reverse=True,
    )
    party_payment_entries = sorted(
        (payment for payment in all_party_payments if payment.party_id in visible_party_ids),
        key=lambda payment: (payment.payment_date, payment.id),
        reverse=True,
    )

    receipt_query = db.select(Receipt).where(Receipt.party_id.in_(visible_party_ids))
    if year:
        receipt_query = receipt_query.where(db.extract("year", Receipt.payment_date) == year)
    receipts = (
        db.session.execute(receipt_query.order_by(Receipt.payment_date.desc(), Receipt.id.desc())).scalars().all()
    )
    # Fiş numarası almadan önce kaydedilmiş (v5 ve öncesi) hareketler.
    payment_entries = [entry for entry in payment_entries if entry.receipt_id is None]
    party_payment_entries = [entry for entry in party_payment_entries if entry.receipt_id is None]

    years = sorted(
        {m.year for m in db.session.execute(db.select(Makbuz)).scalars().all()} | {date.today().year}, reverse=True
    )

    pending_doctors = [r for r in rows if r["outstanding"] > 0]
    previous_balance_rows = [
        {"party": doctor, "outstanding": doctor.previous_balance_outstanding}
        for doctor in doctors
        if doctor.previous_balance_outstanding > 0
    ]

    return {
        "rows": rows,
        "pending_doctors": pending_doctors,
        "pending_makbuzlar": pending_makbuzlar,
        "payment_entries": payment_entries,
        "party_payment_entries": party_payment_entries,
        "receipts": receipts,
        "receipt_allocations": {receipt.id: _receipt_allocations(receipt, detailed=False) for receipt in receipts},
        "today": date.today(),
        "previous_balance_rows": previous_balance_rows,
        "method_labels": METHOD_LABELS,
        "grand_billed": grand_billed,
        "grand_paid": grand_paid,
        "grand_outstanding": grand_outstanding,
        "search": search,
        "year": year,
        "years": years,
        "active_tab": active_tab,
    }


@payments_bp.route("/")
@login_required
@permissions_required("billing.view")
def list_payments():
    search = request.args.get("search", "").strip()
    year = request.args.get("year", type=year_arg)
    active_tab = request.args.get("tab", "pending")
    data = _get_payments_overview_data(search=search, year=year, active_tab=active_tab)
    return render_template("payments/list.html", **data)


@payments_bp.route("/<int:makbuz_id>/mark-paid", methods=["GET", "POST"])
@login_required
@permissions_required("billing.edit")
def mark_paid(makbuz_id):
    makbuz = db.get_or_404(Makbuz, makbuz_id)
    if makbuz.outstanding_amount <= 0:
        flash("Bu aylık hesap özetinin açık bakiyesi bulunmuyor.", "info")
        return redirect(url_for("payments.list_payments", tab="paid"))

    if request.method == "POST":
        from app.services.validation_service import parse_date, parse_decimal

        paid_date = parse_date(request.form.get("paid_at", "")) or date.today()
        paid_amount = parse_decimal(request.form.get("paid_amount", ""))
        method = request.form.get("payment_method", "cash")
        reference = request.form.get("payment_reference", "").strip() or None
        notes = request.form.get("notes", "").strip() or None

        if paid_amount is None or paid_amount <= 0:
            flash("Geçerli bir ödeme tutarı girin.", "danger")
            return redirect(url_for("payments.mark_paid", makbuz_id=makbuz.id))
        if method not in METHOD_LABELS:
            flash("Geçerli bir ödeme yöntemi seçin.", "danger")
            return redirect(url_for("payments.mark_paid", makbuz_id=makbuz.id))

        try:
            from app.services.makbuz_account_service import record_payment

            receipt = record_payment(
                makbuz,
                payment_date=paid_date,
                amount=paid_amount,
                method=method,
                reference=reference,
                notes=notes,
                created_by_id=current_user.id,
            )
            db.session.commit()
        except (TypeError, ValueError) as exc:
            db.session.rollback()
            logger.exception("Ödeme kaydetme hatası (makbuz_id=%s)", makbuz_id)
            flash(str(exc), "danger")
            return redirect(url_for("payments.mark_paid", makbuz_id=makbuz.id))

        if makbuz.outstanding_amount > 0:
            flash(
                f"{receipt.receipt_no} numaralı fişle kısmi ödeme kaydedildi: {format_tl(paid_amount)}. "
                f"Kalan bakiye: {format_tl(makbuz.outstanding_amount)}",
                "success",
            )
        else:
            flash(f"{receipt.receipt_no} numaralı fişle ödeme kaydedildi: {format_tl(paid_amount)}", "success")
        return redirect(url_for("payments.receipt_detail", receipt_id=receipt.id, yeni=1))

    from app.services.makbuz_account_service import account_statement

    statement = account_statement(makbuz)
    effective_outstanding = statement.total_due

    return render_template(
        "payments/form.html",
        makbuz=makbuz,
        method_labels=METHOD_LABELS,
        today=date.today(),
        effective_outstanding=effective_outstanding,
        statement=statement,
    )


def _collect_form(party: Party | None, status: int = 200):
    from uuid import uuid4
    from app.services.makbuz_account_service import balances_for, party_open_accounts
    from app.services.search_service import tr_fold

    dentists = []
    doctors = list(
        db.session.scalars(db.select(Party).where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True)))
    )
    balances = balances_for([doctor.id for doctor in doctors] + ([party.id] if party else []))
    for doctor in doctors:
        balance = balances[doctor.id]
        dentists.append(
            {
                "id": doctor.id,
                "name": doctor.display_name,
                "meta": f"{format_tl(balance)} açık" if balance > 0 else "Borcu yok",
                "balance": float(balance),
                "phone": doctor.phone or "",
                "tax_id": doctor.tax_id or "",
            }
        )
    # Borcu olanlar önce, kendi içinde Türkçe alfabe sırası.
    dentists.sort(key=lambda d: (d["balance"] <= 0, tr_fold(d["name"])))
    accounts = party_open_accounts(party) if party else []
    party_receipts = []
    if party:
        party_receipts = list(
            db.session.scalars(
                db.select(Receipt)
                .where(Receipt.party_id == party.id, Receipt.voided_at.is_(None))
                .order_by(Receipt.payment_date.desc(), Receipt.id.desc())
                .limit(10)
            )
        )
    balance = balances[party.id] if party else Decimal("0.00")
    context = {
        "party": party,
        "dentists": [{k: d[k] for k in ("id", "name", "meta", "phone", "tax_id")} for d in dentists],
        "accounts": [{"label": a["label"], "outstanding": float(a["outstanding"])} for a in accounts],
        "party_receipts": party_receipts,
        "balance": balance,
        "method_labels": METHOD_LABELS,
        "today": date.today(),
        "form": request.form if request.method == "POST" else {},
        "request_key": request.form.get("request_key") or uuid4().hex,
    }
    if party is None:
        search = request.args.get("search", "").strip()
        year = request.args.get("year", type=year_arg)
        active_tab = request.args.get("tab", "pending")
        overview = _get_payments_overview_data(search=search, year=year, active_tab=active_tab)
        context.update(overview)

    return (
        render_template("payments/collect.html", **context),
        status,
    )


@payments_bp.route("/collect", methods=["GET", "POST"])
@login_required
@permissions_required("billing.edit")
def collect():
    """Doktor bazında tahsilat: dönem seçmeden, dağılım önizlemesiyle tek fiş."""
    from app.services.makbuz_account_service import party_balance, record_party_payment
    from app.services.validation_service import parse_date, parse_decimal

    source = request.form if request.method == "POST" else request.args
    party_id = source.get("party_id", type=int)
    party = db.session.get(Party, party_id) if party_id else None
    if party is not None and party.party_type != PartyType.DENTIST:
        party = None

    if request.method == "GET":
        return _collect_form(party)

    if party is None:
        flash("Tahsilat için bir doktor seçin.", "danger")
        return _collect_form(None, 422)
    amount = parse_decimal(request.form.get("paid_amount", ""))
    method = request.form.get("payment_method", "cash")
    if amount is None or amount <= 0:
        flash("Geçerli bir ödeme tutarı girin.", "danger")
        return _collect_form(party, 422)
    if method not in METHOD_LABELS:
        flash("Geçerli bir ödeme yöntemi seçin.", "danger")
        return _collect_form(party, 422)
    if party_balance(party) <= 0 and not request.form.get("request_key"):
        flash(f"{party.display_name} için açık bakiye bulunmuyor.", "info")
        return _collect_form(party, 422)
    try:
        receipt = record_party_payment(
            party,
            payment_date=parse_date(request.form.get("paid_at", "")) or date.today(),
            amount=amount,
            method=method,
            reference=request.form.get("payment_reference", "").strip() or None,
            notes=request.form.get("notes", "").strip() or None,
            created_by_id=current_user.id,
            request_key=request.form.get("request_key") or None,
        )
        db.session.commit()
    except (TypeError, ValueError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return _collect_form(party, 422)

    remaining = party_balance(party)
    if remaining > 0:
        flash(
            f"{receipt.receipt_no} numaralı fişle {format_tl(amount)} tahsil edildi. Kalan bakiye: {format_tl(remaining)}",
            "success",
        )
    else:
        flash(f"{receipt.receipt_no} numaralı fişle {format_tl(amount)} tahsil edildi. Hesap kapandı.", "success")
    return redirect(url_for("payments.receipt_detail", receipt_id=receipt.id, yeni=1))


@payments_bp.route("/pending/bulk", methods=["POST"])
@login_required
@permissions_required("billing.edit")
def bulk_pending():
    """Ödeme bekleyenlerde toplu işlem: seçilenleri tahsil et ya da (yönetici) özetleri sil."""
    from app.authz import has_permission
    from app.models.models import MakbuzSendLog
    from app.services.makbuz_account_service import record_opening_balance_payment, record_payment
    from app.services.validation_service import parse_date

    back = request.referrer or url_for("payments.list_payments", tab="pending")
    selected = request.form.getlist("selected")
    makbuz_ids = sorted({int(v[2:]) for v in selected if v.startswith("m:") and v[2:].isdigit()})
    opening_ids = sorted({int(v[2:]) for v in selected if v.startswith("o:") and v[2:].isdigit()})
    if not makbuz_ids and not opening_ids:
        flash("Önce listeden en az bir satır seçin.", "danger")
        return redirect(back)

    action = request.form.get("action")
    if action == "delete":
        if not has_permission(current_user, "billing.delete_makbuz"):
            flash("Hesap özeti silme yetkiniz yok.", "danger")
            return redirect(back)
        deleted, skipped = 0, []
        for makbuz in db.session.execute(db.select(Makbuz).where(Makbuz.id.in_(makbuz_ids))).scalars().all():
            if makbuz.payment_entries or makbuz.collected_amount > 0:
                skipped.append(f"{makbuz.party.display_name if makbuz.party else '-'} {makbuz.month:02d}/{makbuz.year}")
                continue
            from app.models.models import EInvoiceDocument

            if db.session.scalar(db.select(EInvoiceDocument.id).where(EInvoiceDocument.makbuz_id == makbuz.id)):
                continue
            db.session.execute(
                db.update(MakbuzSendLog).where(MakbuzSendLog.makbuz_id == makbuz.id).values(makbuz_id=None)
            )
            db.session.delete(makbuz)
            deleted += 1
        db.session.commit()
        message = f"{deleted} aylık hesap özeti silindi."
        if opening_ids:
            message += " Devreden borç satırları silinmez; atlandı."
        if skipped:
            message += f" Ödemesi olduğu için atlananlar: {', '.join(skipped)}."
        flash(message, "warning")
        return redirect(back)

    if action != "collect":
        flash("Geçersiz işlem.", "danger")
        return redirect(back)
    method = request.form.get("payment_method", "cash")
    if method not in METHOD_LABELS:
        flash("Geçerli bir ödeme yöntemi seçin.", "danger")
        return redirect(back)
    paid_at = parse_date(request.form.get("paid_at", "")) or date.today()

    receipts, total = [], Decimal("0.00")
    try:
        for makbuz in db.session.execute(
            db.select(Makbuz).where(Makbuz.id.in_(makbuz_ids)).order_by(Makbuz.year, Makbuz.month)
        ).scalars():
            amount = makbuz.outstanding_amount
            if amount <= 0:
                continue
            receipt = record_payment(
                makbuz, payment_date=paid_at, amount=amount, method=method, created_by_id=current_user.id
            )
            receipts.append(receipt)
            total += amount
        for party in db.session.execute(db.select(Party).where(Party.id.in_(opening_ids))).scalars():
            amount = party.previous_balance_outstanding
            if amount <= 0:
                continue
            receipts.append(
                record_opening_balance_payment(
                    party, payment_date=paid_at, amount=amount, method=method, created_by_id=current_user.id
                )
            )
            total += amount
        db.session.commit()
    except (TypeError, ValueError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(back)

    if not receipts:
        flash("Seçilen satırlarda tahsil edilecek tutar kalmamış.", "info")
        return redirect(back)
    flash(f"{len(receipts)} fişle toplam {format_tl(total)} tahsil edildi.", "success")
    return redirect(url_for("payments.list_payments", tab="paid"))


@payments_bp.route("/receipts/<int:receipt_id>/send", methods=["POST"])
@login_required
@permissions_required("messaging.use")
def send_receipt(receipt_id):
    """Tahsilat fişini PDF olarak doktora WhatsApp ile gönder."""
    from app.services.document_pdf_service import generate_receipt_pdf
    from app.services.http_utils import ascii_filename
    from app.services.makbuz_account_service import party_balance
    from app.services.whatsapp_service import WhatsAppService

    receipt = db.get_or_404(Receipt, receipt_id)
    back = url_for("payments.receipt_detail", receipt_id=receipt.id)
    if receipt.voided_at:
        flash("İptal edilmiş fiş ödeme belgesi olarak gönderilemez.", "danger")
        return redirect(back)
    if not receipt.party or not receipt.party.phone:
        flash("Doktorun telefon numarası kayıtlı değil.", "danger")
        return redirect(back)
    balance = party_balance(receipt.party)
    caption = (
        f"Sayın {receipt.party.display_name}, {receipt.payment_date:%d.%m.%Y} tarihli {format_tl(receipt.amount)} "
        f"ödemeniz alınmıştır (fiş {receipt.receipt_no}). "
        + (f"Güncel bakiyeniz: {format_tl(balance)}." if balance > 0 else "Hesabınızda açık borç kalmamıştır.")
        + " Teşekkür ederiz. Bu belge bilgilendirme amaçlıdır; resmi fatura veya makbuz değildir."
    )
    result = WhatsAppService.send_document(
        receipt.party.phone,
        generate_receipt_pdf(receipt, _receipt_allocations(receipt), METHOD_LABELS),
        ascii_filename(f"odeme_fisi_{receipt.receipt_no}.pdf"),
        caption=caption,
    )
    flash(
        "Ödeme fişi WhatsApp ile gönderildi." if result["success"] else result["message"],
        "success" if result["success"] else "danger",
    )
    return redirect(back)


@payments_bp.route("/parties/<int:party_id>/previous-balance", methods=["GET", "POST"])
@login_required
@permissions_required("billing.edit")
def pay_previous_balance(party_id):
    party = db.get_or_404(Party, party_id)
    outstanding = party.previous_balance_outstanding
    if outstanding <= 0:
        flash("Bu doktorun açık devreden borcu bulunmuyor.", "info")
        return redirect(url_for("payments.list_payments"))

    if request.method == "POST":
        from app.services.validation_service import parse_date, parse_decimal

        payment_date = parse_date(request.form.get("paid_at", "")) or date.today()
        amount = parse_decimal(request.form.get("paid_amount", ""))
        method = request.form.get("payment_method", "cash")
        reference = request.form.get("payment_reference", "").strip() or None
        notes = request.form.get("notes", "").strip() or None

        if amount is None or amount <= 0:
            flash("Geçerli bir ödeme tutarı girin.", "danger")
            return redirect(url_for("payments.pay_previous_balance", party_id=party.id))
        if method not in METHOD_LABELS:
            flash("Geçerli bir ödeme yöntemi seçin.", "danger")
            return redirect(url_for("payments.pay_previous_balance", party_id=party.id))

        from app.services.makbuz_account_service import record_opening_balance_payment

        try:
            receipt = record_opening_balance_payment(
                party,
                payment_date=payment_date,
                amount=amount,
                method=method,
                reference=reference,
                notes=notes,
                created_by_id=current_user.id,
            )
            db.session.commit()
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("payments.pay_previous_balance", party_id=party.id))

        remaining = party.previous_balance_outstanding
        if remaining > 0:
            flash(
                f"{receipt.receipt_no} · devreden borç tahsilatı kaydedildi: {format_tl(amount)}. Kalan: {format_tl(remaining)}",
                "success",
            )
        else:
            flash(f"{receipt.receipt_no} · devreden borç tamamen kapatıldı: {format_tl(amount)}", "success")
        return redirect(url_for("payments.receipt_detail", receipt_id=receipt.id, yeni=1))

    return render_template(
        "payments/previous_balance_form.html",
        party=party,
        outstanding=outstanding,
        method_labels=METHOD_LABELS,
        today=date.today(),
    )


@payments_bp.route("/<int:makbuz_id>/unmark-paid", methods=["POST"])
@login_required
@permissions_required("billing.cancel_makbuz")
def unmark_paid(makbuz_id):
    """Bu özete dokunan bütün tahsilat fişlerini geri al.

    Bir fiş başka dönemlere de dağıtılmış olabilir; yarım geri alma kasada
    yetim parça bırakacağı için fişler bütün parçalarıyla kaldırılır.
    """
    from app.services.makbuz_account_service import sync_makbuz_collection, void_receipt

    makbuz = db.get_or_404(Makbuz, makbuz_id)
    receipts = {entry.receipt for entry in makbuz.payment_entries if entry.receipt is not None}
    legacy_entries = [entry for entry in makbuz.payment_entries if entry.receipt is None]
    for receipt in sorted(receipts, key=lambda r: r.id):
        void_receipt(receipt, actor_id=current_user.id)
    for entry in legacy_entries:
        makbuz.payment_entries.remove(entry)
        db.session.delete(entry)
    db.session.flush()
    sync_makbuz_collection(makbuz)
    db.session.commit()
    numbers = ", ".join(r.receipt_no for r in sorted(receipts, key=lambda r: r.id))
    flash(
        f"Hesap özetine ait tahsilatlar geri alındı{f' (fişler: {numbers})' if numbers else ''}.",
        "warning",
    )
    return redirect(url_for("payments.list_payments"))


def _void_and_report(receipt: Receipt) -> None:
    from app.services.makbuz_account_service import void_receipt

    receipt_no, amount = receipt.receipt_no, receipt.amount
    void_receipt(receipt, actor_id=current_user.id)
    db.session.commit()
    flash(
        f"{receipt_no} numaralı {format_tl(amount)} tutarındaki tahsilat fişi bütün parçalarıyla geri alındı.",
        "warning",
    )


@payments_bp.route("/receipts/<int:receipt_id>/void", methods=["POST"])
@login_required
@permissions_required("billing.delete_payment")
def void_receipt_route(receipt_id):
    _void_and_report(db.get_or_404(Receipt, receipt_id))
    return redirect(url_for("payments.list_payments", tab="paid"))


@payments_bp.route("/entries/<int:payment_id>/delete", methods=["POST"])
@login_required
@permissions_required("billing.delete_payment")
def delete_payment(payment_id):
    payment = db.get_or_404(MakbuzPayment, payment_id)
    if payment.receipt is not None:
        _void_and_report(payment.receipt)
        return redirect(url_for("payments.list_payments", tab="paid"))

    makbuz = payment.makbuz
    makbuz.payment_entries.remove(payment)
    db.session.flush()

    from app.services.makbuz_account_service import sync_makbuz_collection

    sync_makbuz_collection(makbuz)
    db.session.commit()
    flash(
        f"{format_tl(payment.amount)} tutarındaki tahsilat hareketi silindi. "
        f"Güncel kalan: {format_tl(makbuz.outstanding_amount)}",
        "warning",
    )
    return redirect(url_for("payments.list_payments", tab="paid"))


@payments_bp.route("/party-entries/<int:payment_id>/delete", methods=["POST"])
@login_required
@permissions_required("billing.delete_payment")
def delete_party_payment(payment_id):
    payment = db.get_or_404(PartyPayment, payment_id)
    if payment.receipt is not None:
        _void_and_report(payment.receipt)
        return redirect(url_for("payments.list_payments", tab="paid"))
    amount = payment.amount
    db.session.delete(payment)
    db.session.commit()
    flash(
        f"{format_tl(amount)} tutarındaki devreden borç tahsilatı silindi; borç yeniden açıldı.",
        "warning",
    )
    return redirect(url_for("payments.list_payments", tab="paid"))


def _receipt_allocations(receipt: Receipt, detailed: bool = True) -> list[dict]:
    """Fişin mahsup edildiği hesaplar; ``detailed`` ise aylık özetler o ayın işleri ve KDV'siyle birlikte."""
    from app.constants import MONTH_NAMES
    from app.models.models import WorkOrder
    from app.services.work_order_items import line_items

    if receipt.voided_at:
        import json

        return [
            {"label": row["label"], "amount": money(row["amount"]), "period": None}
            for row in json.loads(receipt.allocations_json or "[]")
        ]
    rows = []
    for entry in sorted(receipt.makbuz_entries, key=lambda e: (e.makbuz.year, e.makbuz.month), reverse=True):
        makbuz = entry.makbuz
        if not detailed:
            label = f"{MONTH_NAMES[makbuz.month]} {makbuz.year} hesap özeti"
            rows.append({"label": label, "amount": entry.amount, "period": None})
            continue
        start = date(makbuz.year, makbuz.month, 1)
        end = date(makbuz.year + (makbuz.month == 12), makbuz.month % 12 + 1, 1)
        work_orders = (
            db.session.execute(
                db.select(WorkOrder)
                .where(WorkOrder.party_id == makbuz.party_id, WorkOrder.work_date >= start, WorkOrder.work_date < end)
                .order_by(WorkOrder.work_date, WorkOrder.id)
            )
            .scalars()
            .all()
        )
        rows.append(
            {
                "label": f"{MONTH_NAMES[makbuz.month]} {makbuz.year} hesap özeti",
                "amount": entry.amount,
                "period": {
                    "orders": [{"wo": wo, "lines": line_items(wo)} for wo in work_orders],
                    "subtotal": money(makbuz.subtotal),
                    "vat": money(makbuz.vat_amount),
                    "vat_rate": makbuz.vat_rate,
                    "total": money(makbuz.grand_total),
                    # Fişteki kalan, bu ödeme anındaki kalandır (sonraki ödemeler sayılmaz).
                    "outstanding": max(
                        money(
                            makbuz.grand_total
                            - sum(
                                (
                                    part.amount
                                    for part in makbuz.payment_entries
                                    if (part.receipt_id is not None and part.receipt_id <= receipt.id)
                                    or (part.receipt_id is None and part.payment_date <= receipt.payment_date)
                                ),
                                Decimal("0.00"),
                            )
                        ),
                        Decimal("0.00"),
                    ),
                },
            }
        )
    rows += [{"label": "Devreden (açılış) borcu", "amount": e.amount, "period": None} for e in receipt.party_entries]
    return rows


@payments_bp.route("/receipts/<int:receipt_id>")
@login_required
@permissions_required("billing.view")
def receipt_detail(receipt_id):
    receipt = db.get_or_404(Receipt, receipt_id)
    from app.services.makbuz_account_service import party_balance

    return render_template(
        "payments/receipt.html",
        receipt=receipt,
        allocations=_receipt_allocations(receipt),
        method_labels=METHOD_LABELS,
        balance_after=party_balance(receipt.party),
    )


@payments_bp.route("/receipts/<int:receipt_id>/pdf")
@login_required
@permissions_required("billing.view")
def receipt_pdf(receipt_id):
    from app.services.document_pdf_service import generate_receipt_pdf
    from app.services.http_utils import pdf_response

    receipt = db.get_or_404(Receipt, receipt_id)
    pdf_bytes = generate_receipt_pdf(receipt, _receipt_allocations(receipt), METHOD_LABELS)
    return pdf_response(pdf_bytes, f"odeme_fisi_{receipt.receipt_no}.pdf", download=bool(request.args.get("download")))
