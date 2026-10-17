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
    from decimal import Decimal

    active_doctors = (
        db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True)))
        .scalars()
        .all()
    )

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

    total_alacak_try = money(
        sum(
            (
                doc.previous_balance_outstanding
                + sum(
                    (m.outstanding_amount for m in makbuz_by_party.get(doc.id, []) if m.affects_balance),
                    Decimal("0.00"),
                )
                for doc in active_doctors
            ),
            Decimal("0.00"),
        )
    )

    doctor_balances = []
    for doctor in active_doctors:
        summaries = makbuz_by_party.get(doctor.id, [])
        balance = money(
            doctor.previous_balance_outstanding
            + sum((m.outstanding_amount for m in summaries if m.affects_balance), Decimal("0.00"))
        )
        if balance <= 0:
            continue
        open_summary = next(
            (
                m
                for m in sorted(summaries, key=lambda m: (m.year, m.month), reverse=True)
                if m.outstanding_amount > 0 and m.affects_balance
            ),
            None,
        )
        collection_url = (
            url_for("payments.mark_paid", makbuz_id=open_summary.id)
            if open_summary
            else url_for("payments.pay_previous_balance", party_id=doctor.id)
        )
        doctor_balances.append({"party": doctor, "balance": balance, "collection_url": collection_url})
    doctor_balances.sort(key=lambda row: row["balance"], reverse=True)

    return render_template(
        "dashboard/index.html",
        today=today,
        current_year=current_year,
        current_month=current_month,
        total_dentists=total_dentists,
        monthly_work_orders=monthly_work_orders,
        monthly_total_try=monthly_total_try,
        recent_work_orders=recent_work_orders,
        kasa_rows=kasa_rows,
        kasa_total_work=kasa_total_work,
        kasa_total_payment=kasa_total_payment,
        kasa_total_balance=kasa_total_balance,
        current_rate=current_rate,
        current_usd_rate=current_rate.usd_to_try if current_rate else None,
        total_alacak_try=total_alacak_try,
        doctor_balances=doctor_balances,
    )
