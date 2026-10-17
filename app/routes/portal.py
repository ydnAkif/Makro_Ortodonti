from datetime import date
from decimal import Decimal

from flask import Blueprint, abort, flash, make_response, redirect, render_template, request, url_for
from flask_login import current_user, login_required, logout_user
from sqlalchemy import extract

from app import _get_cached_setting
from app.constants import MONTHS
from app.extensions import db
from app.services.validation_service import month_arg, year_arg
from app.services.http_utils import content_disposition
from app.models.models import Makbuz, Party, PartyPayment, User, WorkOrder, money
from app.services.makbuz_account_service import account_statement

portal_bp = Blueprint("portal", __name__)


@portal_bp.before_request
def _require_portal_enabled():
    if _get_cached_setting("portal_enabled", "false") != "true":
        flash("Hekim self-servis portalı şu anda pasif durumdadır. Ayarlar menüsünden aktif edebilirsiniz.", "warning")
        if current_user.is_authenticated and getattr(current_user, "role", None) != User.ROLE_DENTIST:
            return redirect(url_for("dashboard.index"))
        # Açık bir doktor oturumu kapatılmazsa /login onu tekrar portala
        # gönderir ve tarayıcı sonsuz yönlendirmeye girer.
        if current_user.is_authenticated:
            logout_user()
        return redirect(url_for("auth.login"))


def _build_portal_account_summary(party: Party) -> dict[str, Decimal]:
    makbuzlar = list(db.session.execute(db.select(Makbuz).where(Makbuz.party_id == party.id)).scalars().all())
    party_payments_sum = db.session.scalar(
        db.select(db.func.coalesce(db.func.sum(PartyPayment.amount), Decimal("0.00"))).where(
            PartyPayment.party_id == party.id
        )
    ) or Decimal("0.00")
    makbuz_paid_sum = sum((m.collected_amount for m in makbuzlar), Decimal("0.00"))
    makbuz_outstanding = sum((m.outstanding_amount for m in makbuzlar if m.affects_balance), Decimal("0.00"))
    return {
        "total_paid": money(makbuz_paid_sum + party_payments_sum),
        "outstanding_balance": money(makbuz_outstanding + party.previous_balance_outstanding),
    }


def _resolve_portal_party() -> Party:
    if current_user.role == User.ROLE_DENTIST:
        if not current_user.party_id:
            abort(403)
        party = db.session.get(Party, current_user.party_id)
        if not party or not party.is_active:
            abort(403)
        return party

    party_id = request.args.get("party_id", type=int)
    if party_id:
        return db.get_or_404(Party, party_id)
    first_party = db.session.execute(
        db.select(Party).where(Party.is_active.is_(True)).order_by(Party.id.asc()).limit(1)
    ).scalar_one_or_none()
    if not first_party:
        abort(404)
    return first_party


@portal_bp.route("/")
@login_required
def index():
    """Diş Hekimi Self-Servis Portalı: Doktor yalnızca kendi işlerini, ekstrelerini ve bakiyesini görür."""
    party = _resolve_portal_party()
    today = date.today()
    year = request.args.get("year", today.year, type=year_arg)
    month = request.args.get("month", today.month, type=month_arg)

    work_orders = list(
        db.session.execute(
            db.select(WorkOrder)
            .where(
                WorkOrder.party_id == party.id,
                extract("year", WorkOrder.work_date) == year,
                extract("month", WorkOrder.work_date) == month,
            )
            .order_by(WorkOrder.work_date.desc(), WorkOrder.id.desc())
        )
        .scalars()
        .all()
    )

    period_total = sum((wo.total_price for wo in work_orders), Decimal("0.00"))
    makbuz = db.session.execute(
        db.select(Makbuz).where(Makbuz.party_id == party.id, Makbuz.year == year, Makbuz.month == month)
    ).scalar_one_or_none()
    statement = account_statement(makbuz) if makbuz else None
    account_summary = _build_portal_account_summary(party)

    all_makbuzlar = list(
        db.session.execute(
            db.select(Makbuz).where(Makbuz.party_id == party.id).order_by(Makbuz.year.desc(), Makbuz.month.desc())
        )
        .scalars()
        .all()
    )

    return render_template(
        "portal/index.html",
        party=party,
        year=year,
        month=month,
        months=MONTHS,
        work_orders=work_orders,
        period_total=period_total,
        makbuz=makbuz,
        statement=statement,
        account_summary=account_summary,
        all_makbuzlar=all_makbuzlar,
    )


@portal_bp.route("/makbuz/<int:makbuz_id>/pdf")
@login_required
def pdf_makbuz(makbuz_id: int):
    """Doktorun kendi aylık hesap özeti PDF'ini indirmesi/önizlemesi."""
    from app.services.makbuz_pdf_service import generate_makbuz_pdf

    makbuz = db.get_or_404(Makbuz, makbuz_id)
    if current_user.role == User.ROLE_DENTIST and makbuz.party_id != current_user.party_id:
        flash("Bu belgeyi görüntüleme yetkiniz yok.", "danger")
        return redirect(url_for("portal.index"))

    work_orders = list(
        db.session.execute(
            db.select(WorkOrder)
            .where(
                WorkOrder.party_id == makbuz.party_id,
                extract("year", WorkOrder.work_date) == makbuz.year,
                extract("month", WorkOrder.work_date) == makbuz.month,
            )
            .order_by(WorkOrder.work_date.desc())
        )
        .scalars()
        .all()
    )
    pdf_bytes = generate_makbuz_pdf(makbuz, work_orders)
    filename = f"hesap_ozeti_{makbuz.year}_{makbuz.month:02d}.pdf"
    disposition = "attachment" if request.args.get("download") else "inline"
    response = make_response(pdf_bytes)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = content_disposition(filename, download=disposition == "attachment")
    return response
