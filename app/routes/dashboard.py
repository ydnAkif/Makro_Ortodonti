from flask import Blueprint, render_template, redirect, url_for, request
from flask_login import login_required, current_user
from datetime import date, datetime, timedelta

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
    period = request.args.get("donem", "bu-ay")
    if period not in {"bu-ay", "gecen-ay", "yil"}:
        period = "bu-ay"
    end = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
    start = today.replace(day=1)
    if period == "gecen-ay":
        end = start
        start = (start - timedelta(days=1)).replace(day=1)
    elif period == "yil":
        start = date(today.year, 1, 1)
        end = date(today.year + 1, 1, 1)
    period_title = {"bu-ay": "Bu ay", "gecen-ay": "Geçen ay", "yil": "Bu yıl"}[period]

    monthly_work_orders = (
        db.session.execute(
            db.select(db.func.count(WorkOrder.id)).where(
                WorkOrder.work_date >= start,
                WorkOrder.work_date < end,
            )
        ).scalar()
        or 0
    )

    monthly_total_try = (
        db.session.execute(
            db.select(db.func.coalesce(db.func.sum(WorkOrder.total_price), 0)).where(
                WorkOrder.work_date >= start,
                WorkOrder.work_date < end,
            )
        ).scalar()
        or 0
    )

    # Son 6 ayın iş tutarı: eğilim rozeti ve küçük grafik için.
    from app.constants import MONTH_NAMES

    work_series = []
    for back in range(5, -1, -1):
        y, m = current_year, current_month - back
        while m < 1:
            y, m = y - 1, m + 12
        total = (
            db.session.execute(
                db.select(db.func.coalesce(db.func.sum(WorkOrder.total_price), 0)).where(
                    extract("year", WorkOrder.work_date) == y,
                    extract("month", WorkOrder.work_date) == m,
                )
            ).scalar()
            or 0
        )
        work_series.append({"label": MONTH_NAMES[m][:3], "value": float(total)})

    # Bu ayın takvim ısı haritası: gün başına iş sayısı ve tutarı.
    import calendar as _calendar

    day_rows = db.session.execute(
        db.select(
            WorkOrder.work_date, db.func.count(WorkOrder.id), db.func.coalesce(db.func.sum(WorkOrder.total_price), 0)
        )
        .where(
            extract("year", WorkOrder.work_date) == current_year,
            extract("month", WorkOrder.work_date) == current_month,
        )
        .group_by(WorkOrder.work_date)
    ).all()
    per_day = {row[0].day: (int(row[1]), float(row[2])) for row in day_rows}
    busiest = max((count for count, _total in per_day.values()), default=0)
    first_weekday, days_in_month = _calendar.monthrange(current_year, current_month)
    heatmap = {
        "offset": first_weekday,
        "days": [
            {
                "day": day,
                "count": per_day.get(day, (0, 0))[0],
                "total": per_day.get(day, (0, 0))[1],
                "level": 0 if not per_day.get(day) else min(4, 1 + (per_day[day][0] * 3) // max(busiest, 1)),
                "is_today": day == today.day,
                "is_future": day > today.day,
            }
            for day in range(1, days_in_month + 1)
        ],
    }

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
        collection_url = url_for("payments.collect", party_id=doctor.id)
        doctor_balances.append({"party": doctor, "balance": balance, "collection_url": collection_url})
    doctor_balances.sort(key=lambda row: row["balance"], reverse=True)

    from app.services.backup_service import latest_backup_time
    from app.services.cashflow_service import build_cashflow
    from app.models.models import Receipt

    cashflow = build_cashflow(today)
    from app.services.cashflow_service import _collections_by_month

    period_collected = money(sum(_collections_by_month(start, end - timedelta(days=1)).values(), Decimal("0.00")))
    missing_count = sum(bool(doctor.missing_fields) for doctor in active_doctors)
    prev_year, prev_month = (current_year - 1, 12) if current_month == 1 else (current_year, current_month - 1)
    pending_send_count = (
        db.session.scalar(
            db.select(db.func.count(Makbuz.id))
            .join(Party, Makbuz.party_id == Party.id)
            .where(
                Makbuz.year == prev_year,
                Makbuz.month == prev_month,
                Makbuz.status == Makbuz.STATUS_DRAFT,
                Makbuz.grand_total > 0,
                Party.is_active.is_(True),
            )
        )
        or 0
    )
    overdue_count = sum(1 for debtor in cashflow.debtors if (debtor.oldest_days or 0) > 60)
    recent_receipts = (
        db.session.execute(
            db.select(Receipt)
            .where(Receipt.voided_at.is_(None))
            .order_by(Receipt.payment_date.desc(), Receipt.id.desc())
            .limit(6)
        )
        .scalars()
        .all()
    )
    hour = datetime.now().hour
    greeting = "Günaydın" if hour < 12 else ("İyi akşamlar" if hour >= 18 else "İyi günler")

    last_backup = latest_backup_time()
    backup_stale = last_backup is None or datetime.now() - last_backup > timedelta(hours=26)
    return render_template(
        "dashboard/index.html",
        reminders=list(
            db.session.scalars(
                db.select(Party)
                .where(Party.is_active.is_(True), Party.reminder_date <= today)
                .order_by(Party.reminder_date, Party.id)
            )
        ),
        period=period,
        period_title=period_title,
        work_period_year=start.year,
        work_period_month=start.month,
        period_collected=period_collected,
        missing_count=missing_count,
        cf=cashflow,
        greeting=greeting,
        pending_send_count=pending_send_count,
        prev_period=(prev_year, prev_month),
        overdue_count=overdue_count,
        last_backup=last_backup,
        backup_stale=backup_stale,
        recent_receipts=recent_receipts,
        today=today,
        current_year=current_year,
        current_month=current_month,
        total_dentists=total_dentists,
        monthly_work_orders=monthly_work_orders,
        monthly_total_try=monthly_total_try,
        work_series=work_series,
        heatmap=heatmap,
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
