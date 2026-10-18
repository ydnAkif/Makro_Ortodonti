import logging

from flask import Blueprint, render_template, redirect, url_for, flash, request, Response
from flask_login import login_required
from datetime import date, timedelta
from decimal import Decimal

from app.extensions import db
from app.services.validation_service import month_arg, year_arg, parse_date
from app.services.http_utils import content_disposition
from app.models.models import Party, PartyType, WorkOrder, Makbuz, MakbuzPayment, money
from app.authz import permissions_required
from app.services.party_service import PartyService
from app.services.search_service import tr_contains, tr_order, tr_fold
from app.services.reports_pdf_service import generate_work_orders_pdf
from app.services.settings_service import get_clinic_identity
from app.constants import MONTHS
from app.services.formatting import format_tl
from app.services.makbuz_account_service import balances_for

logger = logging.getLogger(__name__)
parties_bp = Blueprint("parties", __name__)


@parties_bp.route("/")
@login_required
@permissions_required("clinical.view")
def list_parties():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "active").strip()
    if status not in ("active", "inactive", "all"):
        status = "active"
    today = date.today()

    query = db.select(Party).where(
        Party.party_type == PartyType.DENTIST,
    )
    if status == "active":
        query = query.where(Party.is_active.is_(True))
    elif status == "inactive":
        query = query.where(Party.is_active.is_(False))

    if request.args.get("borclu") == "1":
        candidate_ids = list(db.session.scalars(query.with_only_columns(Party.id)))
        debtor_ids = [pid for pid, balance in balances_for(candidate_ids).items() if balance > 0]
        query = query.where(Party.id.in_(debtor_ids or [-1]))

    if request.args.get("eksik") == "1":

        def _blank(column):
            return db.or_(column.is_(None), db.func.trim(column) == "")

        query = query.where(
            db.or_(
                _blank(Party.phone),
                db.and_(
                    Party.applies_kdv.is_(True),
                    db.or_(
                        _blank(Party.email), _blank(Party.tax_id), _blank(Party.tax_office), _blank(Party.billing_title)
                    ),
                ),
            )
        )

    if search:
        phone_digits = search.replace(" ", "").replace("-", "")
        query = query.where(
            db.or_(
                tr_contains(Party.name, search),
                tr_contains(Party.tax_id, search),
                tr_contains(Party.email, search),
                db.func.replace(db.func.replace(Party.phone, " ", ""), "-", "").ilike(f"%{phone_digits}%"),
            )
        )

    month_scope = (Makbuz.party_id == Party.id, Makbuz.year == today.year, Makbuz.month == today.month)
    month_total = db.select(Makbuz.grand_total).where(*month_scope).correlate(Party).scalar_subquery()
    month_paid = (
        db.select(db.func.sum(MakbuzPayment.amount)).join(Makbuz).where(*month_scope).correlate(Party).scalar_subquery()
    )
    legacy_paid = db.select(Makbuz.paid_amount).where(*month_scope).correlate(Party).scalar_subquery()
    sort = request.args.get("sirala", "ad")
    key = sort.lstrip("-")
    column = {
        "ad": tr_order(Party.name),
        "telefon": Party.phone,
        "kayit": Party.created_at,
        "aylik": db.func.coalesce(month_total, 0),
        "odenen": db.func.coalesce(month_paid, legacy_paid, 0),
    }.get(key)
    if key == "bakiye":
        from sqlalchemy import case

        candidate_ids = list(db.session.scalars(query.with_only_columns(Party.id)))
        balances = balances_for(candidate_ids)
        column = case(balances, value=Party.id, else_=0) if balances else Party.id
    if column is None:
        column = tr_order(Party.name)
    query = query.order_by(column.desc() if sort.startswith("-") else column.asc(), Party.id)
    pagination = db.paginate(
        query, page=max(request.args.get("page", 1, type=int), 1), per_page=24, max_per_page=100, error_out=False
    )
    parties = pagination.items

    page_party_ids = [p.id for p in parties]
    kasa_by_party: dict[int, dict] = {}
    page_balances = balances_for(page_party_ids)

    if page_party_ids:
        all_makbuzlar = db.session.execute(db.select(Makbuz).where(Makbuz.party_id.in_(page_party_ids))).scalars().all()

        makbuzlar_by_party: dict[int, list[Makbuz]] = {}
        for m in all_makbuzlar:
            makbuzlar_by_party.setdefault(m.party_id, []).append(m)

        for p in parties:
            party_makbuzlar = makbuzlar_by_party.get(p.id, [])
            total_balance = page_balances.get(p.id, Decimal("0.00"))

            current_m = next((m for m in party_makbuzlar if m.year == today.year and m.month == today.month), None)

            kasa_by_party[p.id] = {
                "work_total": money(current_m.grand_total) if current_m else Decimal("0.00"),
                "vat_total": (money(current_m.vat_amount) if current_m.vat_applied else None) if current_m else None,
                "payment_total": money(
                    sum(
                        (entry.amount for entry in current_m.payment_entries),
                        Decimal("0.00"),
                    )
                )
                if current_m and current_m.payment_entries
                else (money(current_m.paid_amount or Decimal("0.00")) if current_m else Decimal("0.00")),
                "balance": total_balance,
            }
    else:
        for p in parties:
            kasa_by_party[p.id] = {
                "work_total": Decimal("0.00"),
                "vat_total": None,
                "payment_total": Decimal("0.00"),
                "balance": p.previous_balance_outstanding,
            }

    # System-wide overall metrics for top summary cards
    total_doctors_count = (
        db.session.scalar(
            db.select(db.func.count(Party.id)).where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True))
        )
        or 0
    )

    current_month_start = date(today.year, today.month, 1)
    next_month_start = date(today.year + (today.month == 12), today.month % 12 + 1, 1)

    current_month_makbuz_sum = db.session.scalar(
        db.select(db.func.coalesce(db.func.sum(Makbuz.grand_total), Decimal("0.00")))
        .join(Party, Makbuz.party_id == Party.id)
        .where(
            Party.party_type == PartyType.DENTIST,
            Party.is_active.is_(True),
            Makbuz.year == today.year,
            Makbuz.month == today.month,
        )
    ) or Decimal("0.00")

    parties_with_current_makbuz = db.select(Makbuz.party_id).where(
        Makbuz.year == today.year,
        Makbuz.month == today.month,
    )

    current_month_wo_without_makbuz_sum = db.session.scalar(
        db.select(db.func.coalesce(db.func.sum(WorkOrder.total_price), Decimal("0.00")))
        .join(Party, WorkOrder.party_id == Party.id)
        .where(
            Party.party_type == PartyType.DENTIST,
            Party.is_active.is_(True),
            WorkOrder.work_date >= current_month_start,
            WorkOrder.work_date < next_month_start,
            ~WorkOrder.party_id.in_(parties_with_current_makbuz),
        )
    ) or Decimal("0.00")

    current_month_work_total = money(current_month_makbuz_sum + current_month_wo_without_makbuz_sum)

    all_active_parties = (
        db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True)))
        .scalars()
        .all()
    )
    all_party_ids = [p.id for p in all_active_parties]
    sum_prev_balances = money(
        sum(
            (p.previous_balance_outstanding for p in all_active_parties),
            Decimal("0.00"),
        )
    )

    if all_party_ids:
        active_summaries = (
            db.session.execute(
                db.select(Makbuz).where(
                    Makbuz.party_id.in_(all_party_ids),
                )
            )
            .scalars()
            .all()
        )
        total_summary_outstanding = money(
            sum(
                (summary.outstanding_amount for summary in active_summaries if summary.affects_balance),
                Decimal("0.00"),
            )
        )
    else:
        total_summary_outstanding = Decimal("0.00")

    total_clinic_balance = money(total_summary_outstanding + sum_prev_balances)

    kasa_page_total_work = money(sum((row["work_total"] for row in kasa_by_party.values()), Decimal("0.00")))
    kasa_page_total_payment = money(sum((row["payment_total"] for row in kasa_by_party.values()), Decimal("0.00")))
    kasa_page_total_balance = money(sum((row["balance"] for row in kasa_by_party.values()), Decimal("0.00")))

    # Canlı arama yalnızca sonuç tablosunu ister; sayfa yeniden yüklenmez.
    template = "parties/_results.html" if request.args.get("partial") == "1" else "parties/list.html"
    return render_template(
        template,
        parties=parties,
        search=search,
        status=status,
        pagination=pagination,
        summary_month=today,
        kasa_by_party=kasa_by_party,
        kasa_page_total_work=kasa_page_total_work,
        kasa_page_total_payment=kasa_page_total_payment,
        kasa_page_total_balance=kasa_page_total_balance,
        total_doctors_count=total_doctors_count,
        current_month_work_total=current_month_work_total,
        total_clinic_balance=total_clinic_balance,
    )


@parties_bp.route("/<int:party_id>/summary/pdf", strict_slashes=False)
@login_required
@permissions_required("clinical.view")
def export_party_summary_pdf(party_id):
    """PDF export for a single doctor's monthly or yearly work-order summary."""
    party = db.get_or_404(Party, party_id)
    today = date.today()

    view = request.args.get("view", "month")
    year = request.args.get("year", today.year, type=year_arg)
    month = request.args.get("month", today.month, type=month_arg)

    if view == "year":
        period_start = date(year, 1, 1)
        period_end = date(year + 1, 1, 1)
        period_label = f"{party.display_name} · {year} Yılı"
    else:
        view = "month"
        try:
            period_start = date(year, month, 1)
        except ValueError:
            year, month = today.year, today.month
            period_start = date(year, month, 1)
        period_end = date(year + (month == 12), month % 12 + 1, 1)
        period_label = f"{party.display_name} · {MONTHS[month - 1][1]} {year}"

    work_orders = (
        db.session.execute(
            db.select(WorkOrder)
            .where(
                WorkOrder.party_id == party.id,
                WorkOrder.work_date >= period_start,
                WorkOrder.work_date < period_end,
            )
            .order_by(WorkOrder.work_date.desc(), WorkOrder.id.desc())
        )
        .scalars()
        .all()
    )

    clinic = get_clinic_identity()

    period_total = money(sum((wo.total_price for wo in work_orders), Decimal("0.00")))
    pdf_bytes = generate_work_orders_pdf(
        clinic_name=clinic["clinic_name"],
        clinic_phone=clinic["clinic_phone"],
        clinic_email=clinic["clinic_email"],
        period_label=period_label,
        work_orders=work_orders,
        doctor_count=1,
        period_total=period_total,
    )

    safe_name = "_".join((party.display_name or "doktor").lower().split())
    filename = f"ozet_{safe_name}_{view}_{year}{f'_{month:02d}' if view == 'month' else ''}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": content_disposition(filename)},
    )


@parties_bp.route("/add", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def add_party():
    if request.method == "POST":
        from sqlalchemy.exc import IntegrityError

        try:
            party = PartyService.create_party(dict(request.form))
        except ValueError as exc:
            flash(str(exc), "danger")
            return render_template("parties/form.html", party=None)
        except IntegrityError:
            db.session.rollback()
            flash("Aynı isim ve telefon numarasına sahip bir doktor zaten kayıtlı.", "danger")
            return render_template("parties/form.html", party=None)

        flash(f"{party.display_name} başarıyla eklendi.", "success")
        return redirect(url_for("parties.detail_party", party_id=party.id))

    return render_template("parties/form.html", party=None)


def _party_timeline(party: Party, limit: int = 8) -> list[dict]:
    """Doktorun son hareketleri: iş emirleri, ödeme fişleri ve WhatsApp gönderimleri."""
    from app.models.models import MakbuzSendLog, Receipt
    from app.constants import MONTH_NAMES

    events: list[dict] = []
    for wo in db.session.execute(
        db.select(WorkOrder).where(WorkOrder.party_id == party.id).order_by(WorkOrder.id.desc()).limit(limit)
    ).scalars():
        events.append(
            {
                "when": wo.work_date,
                "kind": "work",
                "icon": "clipboard2-plus",
                "title": f"{wo.patient_name} · {', '.join(wo.apparatus_names) or 'iş emri'}",
                "amount": wo.total_price,
                "url": url_for("work_orders.edit_work_order", party_id=party.id, wo_id=wo.id),
            }
        )
    for receipt in db.session.execute(
        db.select(Receipt)
        .where(Receipt.party_id == party.id, Receipt.voided_at.is_(None))
        .order_by(Receipt.id.desc())
        .limit(limit)
    ).scalars():
        events.append(
            {
                "when": receipt.payment_date,
                "kind": "payment",
                "icon": "wallet2",
                "title": f"Ödeme alındı · {receipt.receipt_no}",
                "amount": receipt.amount,
                "url": url_for("payments.receipt_detail", receipt_id=receipt.id),
            }
        )
    for log in db.session.execute(
        db.select(MakbuzSendLog)
        .where(MakbuzSendLog.party_id == party.id)
        .order_by(MakbuzSendLog.id.desc())
        .limit(limit)
    ).scalars():
        events.append(
            {
                "when": log.created_at.date() if log.created_at else date.today(),
                "kind": "sent" if log.success else "failed",
                "icon": "whatsapp" if log.success else "exclamation-triangle",
                "title": f"{MONTH_NAMES[log.month]} {log.year} özeti "
                + ("WhatsApp ile gönderildi" if log.success else "gönderilemedi"),
                "amount": None,
                "url": url_for("makbuzlar.detail_makbuz", party_id=party.id, year=log.year, month=log.month),
            }
        )
    events.sort(key=lambda event: event["when"], reverse=True)
    return events[:limit]


@parties_bp.route("/<int:party_id>")
@login_required
@permissions_required("clinical.view")
def detail_party(party_id):
    party = db.get_or_404(Party, party_id)

    today = date.today()
    view = request.args.get("view", "month")
    year = request.args.get("year", today.year, type=year_arg)

    if view == "all":
        month = None
        period_work_orders = (
            db.session.execute(
                db.select(WorkOrder)
                .where(WorkOrder.party_id == party_id)
                .order_by(WorkOrder.work_date.desc(), WorkOrder.id.desc())
            )
            .scalars()
            .all()
        )
    elif view == "year":
        month = None
        period_start = date(year, 1, 1)
        period_end = date(year + 1, 1, 1)
        period_work_orders = (
            db.session.execute(
                db.select(WorkOrder)
                .where(
                    WorkOrder.party_id == party_id,
                    WorkOrder.work_date >= period_start,
                    WorkOrder.work_date < period_end,
                )
                .order_by(WorkOrder.work_date.desc(), WorkOrder.id.desc())
            )
            .scalars()
            .all()
        )
    else:
        view = "month"
        month = request.args.get("month", today.month, type=month_arg)
        try:
            period_start = date(year, month, 1)
        except ValueError:
            year, month = today.year, today.month
            period_start = date(year, month, 1)
        period_end = date(year + (month == 12), month % 12 + 1, 1)
        period_work_orders = (
            db.session.execute(
                db.select(WorkOrder)
                .where(
                    WorkOrder.party_id == party_id,
                    WorkOrder.work_date >= period_start,
                    WorkOrder.work_date < period_end,
                )
                .order_by(WorkOrder.work_date.desc(), WorkOrder.id.desc())
            )
            .scalars()
            .all()
        )

    search = request.args.get("search", "").strip()
    if search:
        folded_search = tr_fold(search)
        work_orders = [
            wo
            for wo in period_work_orders
            if folded_search
            in tr_fold(
                " ".join(
                    filter(
                        None,
                        [
                            wo.patient_name,
                            wo.apparatus_type,
                            wo.extra_addons,
                            wo.notes,
                        ],
                    )
                )
            )
        ]
    else:
        work_orders = period_work_orders

    total_apparatus = sum((wo.apparatus_price for wo in period_work_orders), Decimal("0.00"))
    total_extra = sum((wo.extra_price for wo in period_work_orders), Decimal("0.00"))
    total_overall = sum((wo.total_price for wo in period_work_orders), Decimal("0.00"))

    period_makbuz = None
    if view == "month":
        period_makbuz = db.session.execute(
            db.select(Makbuz).where(
                Makbuz.party_id == party_id,
                Makbuz.year == year,
                Makbuz.month == month,
            )
        ).scalar_one_or_none()
    total_vat = period_makbuz.vat_amount if period_makbuz else Decimal("0.00")
    total_with_vat = total_overall + total_vat

    year_start = date(year, 1, 1)
    year_end = date(year + 1, 1, 1)
    year_work_orders = (
        db.session.execute(
            db.select(WorkOrder).where(
                WorkOrder.party_id == party_id,
                WorkOrder.work_date >= year_start,
                WorkOrder.work_date < year_end,
            )
        )
        .scalars()
        .all()
    )
    year_total_apparatus = sum((wo.apparatus_price for wo in year_work_orders), Decimal("0.00"))
    year_total_extra = sum((wo.extra_price for wo in year_work_orders), Decimal("0.00"))
    year_total_overall = sum((wo.total_price for wo in year_work_orders), Decimal("0.00"))
    year_work_order_count = len(year_work_orders)

    monthly_totals = _compute_monthly_totals(party_id, year, year_work_orders)
    year_total_vat = money(
        sum(
            (month_total["vat"] for month_total in monthly_totals),
            Decimal("0.00"),
        )
    )
    year_total_with_vat = money(year_total_overall + year_total_vat)

    previous_periods_debt = _compute_previous_debt(party_id, year, month, view)

    devreden_total = previous_periods_debt + party.previous_balance_outstanding

    oldest_work_date = db.session.scalar(
        db.select(db.func.min(WorkOrder.work_date)).where(WorkOrder.party_id == party_id)
    )
    first_year = min(oldest_work_date.year if oldest_work_date else today.year, year)
    last_year = max(today.year + 1, year)

    if view == "month":
        previous_month_date = period_start - timedelta(days=1)
        prev_nav_year = previous_month_date.year
        prev_nav_month = previous_month_date.month
        next_nav_year = period_end.year
        next_nav_month = period_end.month
    else:
        prev_nav_year = year - 1
        prev_nav_month = 1
        next_nav_year = year + 1
        next_nav_month = 1

    if view == "month":
        period_label = f"{MONTHS[month - 1][1]} {year}"
    elif view == "all":
        period_label = "Tüm Zamanlar"
    else:
        period_label = f"{year} Yılı"

    from app.models.models import User

    portal_user = db.session.execute(
        db.select(User).where(User.party_id == party_id, User.role == User.ROLE_DENTIST)
    ).scalar_one_or_none()

    account_summaries = list(db.session.execute(db.select(Makbuz).where(Makbuz.party_id == party_id)).scalars())
    period_summaries = [
        m for m in account_summaries if view == "all" or (m.year == year and (view == "year" or m.month == month))
    ]
    account_outstanding = money(
        party.previous_balance_outstanding
        + sum((m.outstanding_amount for m in account_summaries if m.affects_balance), Decimal("0.00"))
    )
    # Dönem tahsilatı = dönemde alınan ödemeler (fiş tarihi); en eski borca düşen ödemeler de görünür.
    from app.services.makbuz_account_service import received_between

    if view == "all":
        period_collected = received_between(party_id, date(2000, 1, 1), date(9999, 12, 31))
    elif view == "year":
        period_collected = received_between(party_id, date(year, 1, 1), date(year, 12, 31))
    else:
        import calendar

        period_collected = received_between(
            party_id, date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
        )
    period_grand_total = money(total_overall + sum((m.vat_amount for m in period_summaries), Decimal("0.00")))
    open_summary = next(
        (
            m
            for m in sorted(account_summaries, key=lambda m: (m.year, m.month), reverse=True)
            if m.outstanding_amount > 0 and m.affects_balance
        ),
        None,
    )
    collection_url = (
        url_for("payments.collect", party_id=party.id)
        if open_summary or party.previous_balance_outstanding > 0
        else None
    )

    default_tab = "isler" if any(key in request.args for key in ("view", "year", "month", "search")) else "ozet"
    active_tab = request.args.get("sekme", default_tab)
    if active_tab not in {"ozet", "isler", "ekstre", "odemeler", "bilgiler"}:
        active_tab = "ozet"
    from app.models.models import Receipt

    receipts = list(
        db.session.scalars(
            db.select(Receipt)
            .where(Receipt.party_id == party.id, Receipt.voided_at.is_(None))
            .order_by(Receipt.payment_date.desc(), Receipt.id.desc())
        )
    )
    ledger = None
    preset = "year"
    if active_tab == "ekstre":
        from app.routes.ledger import _ledger_from_request

        ledger, preset = _ledger_from_request(party)
    from app.services.ledger_service import PRESETS

    timeline = _party_timeline(party)
    return render_template(
        "parties/detail.html",
        active_tab=active_tab,
        receipts=receipts,
        last_receipt=receipts[0] if receipts else None,
        ledger=ledger,
        preset=preset,
        presets=PRESETS,
        current_balance=account_outstanding,
        timeline=timeline,
        party=party,
        portal_user=portal_user,
        account_outstanding=account_outstanding,
        open_summaries=sorted(
            (m for m in account_summaries if m.affects_balance and m.outstanding_amount > 0),
            key=lambda m: (m.year, m.month),
        ),
        last_sent_summary=max((m for m in account_summaries if m.sent_at), key=lambda m: m.sent_at, default=None),
        period_collected=period_collected,
        period_grand_total=period_grand_total,
        collection_url=collection_url,
        today=today,
        work_orders=work_orders,
        period_work_order_count=len(period_work_orders),
        search=search,
        view=view,
        year=year,
        month=month,
        months=MONTHS,
        years=range(last_year, first_year - 1, -1),
        period_label=period_label,
        previous_year=prev_nav_year,
        previous_month=prev_nav_month,
        next_year=next_nav_year,
        next_month=next_nav_month,
        total_apparatus=total_apparatus,
        total_extra=total_extra,
        total_overall=total_overall,
        total_vat=total_vat,
        total_with_vat=total_with_vat,
        year_total_apparatus=year_total_apparatus,
        year_total_extra=year_total_extra,
        year_total_overall=year_total_overall,
        year_total_vat=year_total_vat,
        year_total_with_vat=year_total_with_vat,
        year_work_order_count=year_work_order_count,
        monthly_totals=monthly_totals,
        previous_periods_debt=previous_periods_debt,
        devreden_total=devreden_total,
        period_makbuz=period_makbuz,
        period_makbuz_status=(
            {
                Makbuz.STATUS_DRAFT: "Taslak",
                Makbuz.STATUS_SENT: "Gönderildi",
                Makbuz.STATUS_PAID: "Ödendi",
            }.get(period_makbuz.status, period_makbuz.status)
            if period_makbuz
            else None
        ),
    )


@parties_bp.route("/<int:party_id>/portal-account", methods=["POST"])
@login_required
@permissions_required("settings.manage")
def manage_portal_account(party_id: int):
    """Doktor için self-servis portal girişi (User.role='dentist') oluşturur veya şifresini günceller."""
    import bcrypt
    from app.models.models import User

    party = db.get_or_404(Party, party_id)
    username = request.form.get("portal_username", "").strip()
    password = request.form.get("portal_password", "")

    if not username or len(password) < 8:
        flash("Portal kullanıcı adı zorunludur ve şifre en az 8 karakter olmalıdır.", "danger")
        return redirect(url_for("parties.detail_party", party_id=party.id))

    existing_other = db.session.execute(
        db.select(User).where(User.username == username, db.or_(User.party_id != party.id, User.party_id.is_(None)))
    ).scalar_one_or_none()
    if existing_other:
        flash(f"'{username}' kullanıcı adı başka bir hesap tarafından kullanılıyor.", "danger")
        return redirect(url_for("parties.detail_party", party_id=party.id))

    portal_user = db.session.execute(
        db.select(User).where(User.party_id == party.id, User.role == User.ROLE_DENTIST)
    ).scalar_one_or_none()

    pw_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    if portal_user:
        portal_user.username = username
        portal_user.password_hash = pw_hash
        portal_user.full_name = party.display_name
        portal_user.is_active = True
        flash(f"{party.display_name} için Hekim Portalı giriş bilgileri güncellendi.", "success")
    else:
        portal_user = User(
            username=username,
            password_hash=pw_hash,
            full_name=party.display_name,
            role=User.ROLE_DENTIST,
            party_id=party.id,
            is_active=True,
        )
        db.session.add(portal_user)
        flash(f"{party.display_name} için Hekim Portalı hesabı oluşturuldu ({username}).", "success")

    db.session.commit()
    return redirect(url_for("parties.detail_party", party_id=party.id))


def _get_party_outstanding(party: Party) -> Decimal:
    """Doktorun devreden borç ve ödenmemiş makbuzlarının toplam açık bakiyesini hesapla."""
    makbuzlar = db.session.execute(db.select(Makbuz).where(Makbuz.party_id == party.id)).scalars().all()

    prev_bal = party.previous_balance_outstanding
    return money(
        sum(
            (m.outstanding_amount for m in makbuzlar if m.affects_balance),
            Decimal("0.00"),
        )
        + prev_bal
    )


def _compute_monthly_totals(party_id: int, year: int, year_work_orders: list) -> list[dict]:
    """12 aylık toplam makbuz verilerini hesapla."""
    summaries = {
        m.month: m
        for m in db.session.scalars(db.select(Makbuz).where(Makbuz.party_id == party_id, Makbuz.year == year))
    }
    monthly_totals = []
    for m in range(1, 13):
        month_wos = [wo for wo in year_work_orders if wo.work_date.month == m]
        month_total = sum((wo.total_price for wo in month_wos), Decimal("0.00"))
        month_makbuz = summaries.get(m)
        monthly_totals.append(
            {
                "month_number": m,
                "month_name": MONTHS[m - 1][1],
                "count": len(month_wos),
                "total": month_total,
                "vat": month_makbuz.vat_amount if month_makbuz else Decimal("0.00"),
                "grand_total": (month_total + month_makbuz.vat_amount) if month_makbuz else month_total,
                "makbuz_status": month_makbuz.status if month_makbuz else None,
            }
        )
    return monthly_totals


def _compute_previous_debt(party_id: int, year: int, month: int | None, view: str) -> Decimal:
    """Bir önceki dönemlere ait ödenmemiş makbuz toplamını hesapla."""
    previous_periods_debt = Decimal("0.00")
    if view == "month" and month is not None:
        prev_makbuzlar = (
            db.session.execute(
                db.select(Makbuz).where(
                    Makbuz.party_id == party_id,
                    (Makbuz.year * 100 + Makbuz.month) < (year * 100 + month),
                )
            )
            .scalars()
            .all()
        )
    else:
        prev_makbuzlar = (
            db.session.execute(
                db.select(Makbuz).where(
                    Makbuz.party_id == party_id,
                    Makbuz.year < year,
                )
            )
            .scalars()
            .all()
        )
    for m in prev_makbuzlar:
        if m.affects_balance and m.outstanding_amount > 0:
            previous_periods_debt += m.outstanding_amount
    return previous_periods_debt


@parties_bp.route("/<int:party_id>/edit", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def edit_party(party_id):
    party = db.get_or_404(Party, party_id)

    if request.method == "POST":
        from sqlalchemy.exc import IntegrityError

        new_is_active = request.form.get("is_active") == "on"
        if not new_is_active and party.is_active:
            outstanding = _get_party_outstanding(party)
            if outstanding > Decimal("0.00"):
                flash(
                    f"Bu doktorun {format_tl(outstanding)} devreden / açık borcu bulunmaktadır. Borcu kapatılmadan pasife alınamaz.",
                    "danger",
                )
                return redirect(url_for("parties.edit_party", party_id=party.id))

        try:
            party = PartyService.update_party(party_id, dict(request.form))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(url_for("parties.edit_party", party_id=party.id))
        except IntegrityError:
            db.session.rollback()
            flash("Aynı isim ve telefon numarasına sahip başka bir doktor zaten kayıtlı.", "danger")
            return redirect(url_for("parties.edit_party", party_id=party.id))

        flash(f"{party.display_name} güncellendi.", "success")
        return redirect(url_for("parties.detail_party", party_id=party.id))

    return render_template("parties/form.html", party=party)


@parties_bp.route("/<int:party_id>/activate", methods=["POST"])
@login_required
@permissions_required("clinical.edit")
def activate_party(party_id):
    party = db.get_or_404(Party, party_id)
    party.is_active = True
    db.session.commit()
    flash(f"{party.display_name} yeniden aktifleştirildi.", "success")
    return redirect(url_for("parties.detail_party", party_id=party.id))


@parties_bp.route("/<int:party_id>/delete", methods=["POST"])
@login_required
@permissions_required("clinical.delete")
def delete_party(party_id):
    party = db.get_or_404(Party, party_id)
    outstanding = _get_party_outstanding(party)
    if outstanding > Decimal("0.00"):
        flash(
            f"Bu doktorun {format_tl(outstanding)} devreden / açık borcu bulunmaktadır. Borcu kapatılmadan doktor silinemez veya pasifleştirilemez.",
            "danger",
        )
        return redirect(url_for("parties.detail_party", party_id=party.id))

    party.is_active = False
    db.session.commit()
    flash(f"{party.display_name} pasife alındı.", "warning")
    return redirect(url_for("parties.list_parties"))


@parties_bp.post("/<int:party_id>/quick-note")
@login_required
@permissions_required("clinical.edit")
def quick_note(party_id):
    party = db.get_or_404(Party, party_id)
    note = request.form.get("quick_note", "").strip()
    raw_date = request.form.get("reminder_date", "").strip()
    reminder = parse_date(raw_date)
    if len(note) > 280 or (raw_date and reminder is None) or (reminder and not note):
        flash("Not en fazla 280 karakter olmalı; hatırlatma için not ve geçerli tarih girin.", "danger")
    else:
        party.quick_note = note or None
        party.reminder_date = reminder
        db.session.commit()
        flash("Hızlı not kaydedildi.", "success")
    return redirect(url_for("parties.detail_party", party_id=party.id))


@parties_bp.post("/selected.xlsx")
@login_required
@permissions_required("clinical.view")
def export_selected_parties():
    import io
    from openpyxl import Workbook
    from app.services.validation_service import neutralize_formula_prefix

    ids = {int(value) for value in request.form.getlist("selected") if value.isdigit()}
    if not ids or len(ids) > 250:
        flash("1–250 doktor seçin.", "danger")
        return redirect(url_for("parties.list_parties"))
    doctors = list(
        db.session.scalars(
            db.select(Party)
            .where(Party.id.in_(ids), Party.party_type == PartyType.DENTIST)
            .order_by(tr_order(Party.name))
        )
    )
    balances = balances_for([p.id for p in doctors])
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Doktorlar"
    sheet.append(["Doktor", "Telefon", "E-posta", "Açık bakiye (TL)"])
    for doctor in doctors:
        sheet.append(
            [
                neutralize_formula_prefix(doctor.name),
                neutralize_formula_prefix(doctor.phone or ""),
                neutralize_formula_prefix(doctor.email or ""),
                str(balances[doctor.id]),
            ]
        )
    sheet.append(["Bilgilendirme amaçlıdır; resmi fatura değildir."])
    out = io.BytesIO()
    workbook.save(out)
    workbook.close()
    return Response(
        out.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": content_disposition("secili_doktorlar.xlsx", download=True)},
    )
