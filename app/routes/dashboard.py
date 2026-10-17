from flask import Blueprint, render_template, redirect, url_for
from flask_login import login_required, current_user
from datetime import date

from app.extensions import db
from app.models.models import Party, PartyType, ExchangeRate, WorkOrder, Makbuz, User, money
from sqlalchemy import extract

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
@login_required
def index():
    if getattr(current_user, "role", None) == User.ROLE_DENTIST:
        return redirect(url_for("portal.index"))

    total_dentists = (
        db.session.execute(
            db.select(db.func.count(Party.id)).where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True))
        ).scalar()
        or 0
    )

    today = date.today()
    current_month = today.month
    current_year = today.year

    monthly_work_orders = (
        db.session.execute(
            db.select(db.func.count(WorkOrder.id)).where(
                extract("year", WorkOrder.work_date) == current_year,
                extract("month", WorkOrder.work_date) == current_month,
            )
        ).scalar()
        or 0
    )

    monthly_total_try = (
        db.session.execute(
            db.select(db.func.coalesce(db.func.sum(WorkOrder.total_price), 0)).where(
                extract("year", WorkOrder.work_date) == current_year,
                extract("month", WorkOrder.work_date) == current_month,
            )
        ).scalar()
        or 0
    )

    monthly_drafts = (
        db.session.execute(
            db.select(db.func.count(Makbuz.id)).where(
                Makbuz.year == current_year,
                Makbuz.month == current_month,
                Makbuz.status == Makbuz.STATUS_DRAFT,
            )
        ).scalar()
        or 0
    )
    awaiting_payment = (
        db.session.execute(db.select(db.func.count(Makbuz.id)).where(Makbuz.status == Makbuz.STATUS_SENT)).scalar() or 0
    )

    recent_work_orders = (
        db.session.execute(
            db.select(WorkOrder)
            .join(Party, WorkOrder.party_id == Party.id)
            .order_by(WorkOrder.created_at.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )

    monthly_makbuzlar = (
        db.session.execute(
            db.select(Makbuz)
            .join(Party, Makbuz.party_id == Party.id)
            .where(
                Makbuz.year == current_year,
                Makbuz.month == current_month,
                Party.is_active.is_(True),
                Party.party_type == PartyType.DENTIST,
            )
            .order_by(Makbuz.grand_total.desc())
        )
        .scalars()
        .all()
    )

    kasa_rows = []
    for m in monthly_makbuzlar:
        vat_display = money(m.vat_amount) if m.vat_applied else None
        kasa_rows.append(
            {
                "doctor_name": m.party.name if m.party else "-",
                "phone": m.party.phone if m.party else "",
                "work_total": money(m.grand_total),
                "vat_total": vat_display,
                "payment_total": money(m.collected_amount),
                "balance": money(m.outstanding_amount),
            }
        )

    kasa_rows.sort(key=lambda row: row["balance"], reverse=True)
    kasa_total_work = money(sum((row["work_total"] for row in kasa_rows), 0))
    kasa_total_payment = money(sum((row["payment_total"] for row in kasa_rows), 0))
    kasa_total_balance = money(sum((row["balance"] for row in kasa_rows), 0))

    current_rate = db.session.execute(
        db.select(ExchangeRate).order_by(ExchangeRate.rate_date.desc()).limit(1)
    ).scalar_one_or_none()
    eur_to_try = float(current_rate.eur_to_try) if current_rate and current_rate.eur_to_try else 0.0
    usd_to_try = float(current_rate.usd_to_try) if current_rate and current_rate.usd_to_try else 0.0

    from app.models.models import Treatment, TreatmentCategory
    from app.services.search_service import tr_order
    from decimal import Decimal

    active_doctors = (
        db.session.execute(
            db.select(Party)
            .where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True))
            .order_by(tr_order(Party.name))
        )
        .scalars()
        .all()
    )

    all_treatments = (
        db.session.execute(db.select(Treatment).where(Treatment.is_active.is_(True)).order_by(tr_order(Treatment.name)))
        .scalars()
        .all()
    )
    ana_islemler_treatments = [t for t in all_treatments if t.category == TreatmentCategory.ANA_ISLEMLER]
    ekstra_islemler_treatments = [t for t in all_treatments if t.category == TreatmentCategory.EKSTRA_ISLEMLER]

    all_dentist_makbuzlar = (
        db.session.execute(
            db.select(Makbuz)
            .join(Party, Makbuz.party_id == Party.id)
            .where(Party.is_active.is_(True), Party.party_type == PartyType.DENTIST)
        )
        .scalars()
        .all()
    )
    makbuz_by_party: dict[int, list[Makbuz]] = {}
    for m in all_dentist_makbuzlar:
        makbuz_by_party.setdefault(m.party_id, []).append(m)

    doctor_ledger_rows = []
    total_alacak_try = Decimal("0.00")
    invoiced_doctor_count = 0
    uninvoiced_doctor_count = 0
    invoiced_month_total_try = Decimal("0.00")

    for doc in active_doctors:
        if doc.applies_kdv:
            invoiced_doctor_count += 1
        else:
            uninvoiced_doctor_count += 1

        doc_makbuzlar = makbuz_by_party.get(doc.id, [])
        curr_m = next((m for m in doc_makbuzlar if m.year == current_year and m.month == current_month), None)
        past_outstanding = sum(
            (
                m.outstanding_amount
                for m in doc_makbuzlar
                if (m.year, m.month) < (current_year, current_month) and m.affects_balance
            ),
            Decimal("0.00"),
        )
        devreden = money(doc.previous_balance_outstanding + past_outstanding)
        bu_ay_net = money(curr_m.subtotal) if curr_m else Decimal("0.00")
        bu_ay_kdv = money(curr_m.vat_amount) if (curr_m and curr_m.vat_applied) else Decimal("0.00")
        bu_ay_toplam = money(curr_m.grand_total) if curr_m else Decimal("0.00")
        bu_ay_odenen = money(curr_m.collected_amount) if curr_m else Decimal("0.00")
        bu_ay_kalan = money(curr_m.outstanding_amount) if (curr_m and curr_m.affects_balance) else Decimal("0.00")
        toplam_kalan = money(devreden + bu_ay_kalan)

        total_alacak_try = money(total_alacak_try + toplam_kalan)
        if doc.applies_kdv:
            invoiced_month_total_try = money(invoiced_month_total_try + bu_ay_toplam)

        doctor_ledger_rows.append(
            {
                "party": doc,
                "makbuz": curr_m,
                "devreden": devreden,
                "bu_ay_net": bu_ay_net,
                "bu_ay_kdv": bu_ay_kdv,
                "bu_ay_toplam": bu_ay_toplam,
                "bu_ay_odenen": bu_ay_odenen,
                "toplam_kalan": toplam_kalan,
            }
        )

    doctor_ledger_rows.sort(key=lambda r: (r["toplam_kalan"], r["bu_ay_toplam"]), reverse=True)

    return render_template(
        "dashboard/index.html",
        today=today,
        current_year=current_year,
        current_month=current_month,
        total_dentists=total_dentists,
        monthly_work_orders=monthly_work_orders,
        monthly_total_try=monthly_total_try,
        monthly_drafts=monthly_drafts,
        awaiting_payment=awaiting_payment,
        recent_work_orders=recent_work_orders,
        kasa_rows=kasa_rows,
        kasa_total_work=kasa_total_work,
        kasa_total_payment=kasa_total_payment,
        kasa_total_balance=kasa_total_balance,
        current_rate=current_rate,
        current_usd_rate=current_rate.usd_to_try if current_rate else None,
        active_doctors=active_doctors,
        ana_islemler_treatments=ana_islemler_treatments,
        ekstra_islemler_treatments=ekstra_islemler_treatments,
        eur_to_try=eur_to_try,
        usd_to_try=usd_to_try,
        doctor_ledger_rows=doctor_ledger_rows,
        total_alacak_try=total_alacak_try,
        invoiced_doctor_count=invoiced_doctor_count,
        uninvoiced_doctor_count=uninvoiced_doctor_count,
        invoiced_month_total_try=invoiced_month_total_try,
    )
