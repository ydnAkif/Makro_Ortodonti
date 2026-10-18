import logging

from flask import Blueprint, render_template, redirect, url_for, flash, request, Response, send_file
from flask_login import login_required
from datetime import date, timedelta
from decimal import Decimal

from app.extensions import db
from app.services.validation_service import month_arg, year_arg
from app.services.http_utils import content_disposition
from app.models.models import Party, PartyType, WorkOrder, Treatment, TreatmentCategory, ExchangeRate, money
from app.authz import permissions_required
from app.services.party_service import PartyService
from app.services.search_service import tr_contains, tr_order
from app.services.validation_service import parse_date
from app.services.exchange_service import get_latest_usd_rate
from app.services.reports_pdf_service import generate_work_orders_pdf
from app.services.settings_service import get_clinic_identity
from app.constants import MONTHS
from app.services.work_order_items import line_items

logger = logging.getLogger(__name__)
work_orders_bp = Blueprint("work_orders", __name__)


def _get_treatments_by_category(category):
    treatments = (
        db.session.execute(
            db.select(Treatment)
            .where(Treatment.category == category, Treatment.is_active.is_(True))
            .order_by(tr_order(Treatment.name))
        )
        .scalars()
        .all()
    )
    return [{"id": t.id, "name": t.name, "price": float(t.price_eur), "currency": t.currency} for t in treatments]


def _get_current_rate():
    rate = db.session.execute(
        db.select(ExchangeRate).order_by(ExchangeRate.rate_date.desc()).limit(1)
    ).scalar_one_or_none()
    return float(rate.eur_to_try) if rate else 0


def _resolve_work_order_query(request_args, *, for_export=False):
    """Helper to parse work order list filters and return period data & query results."""
    today = date.today()
    view = request_args.get("view", "day")
    if view not in ("day", "month", "year", "all"):
        view = "day"

    search = request_args.get("search", "").strip()
    page = max(request_args.get("page", 1, type=int), 1)
    per_page = 50

    year = request_args.get("year", today.year, type=year_arg)
    month = request_args.get("month", today.month, type=month_arg)
    date_str = request_args.get("date", "").strip()
    selected_date = parse_date(date_str) or today

    previous_date = (selected_date - timedelta(days=1)).isoformat()
    next_date = (selected_date + timedelta(days=1)).isoformat()

    prev_nav_month = 12 if month == 1 else month - 1
    prev_nav_year = year - 1 if month == 1 else year
    next_nav_month = 1 if month == 12 else month + 1
    next_nav_year = year + 1 if month == 12 else year

    query = db.select(WorkOrder).join(Party, WorkOrder.party_id == Party.id).where(Party.is_active.is_(True))

    if view == "all":
        period_label = "Tüm Zamanlar"
    elif view == "year":
        period_start = date(year, 1, 1)
        period_end = date(year + 1, 1, 1)
        period_label = f"{year} Yılı"
        query = query.where(
            WorkOrder.work_date >= period_start,
            WorkOrder.work_date < period_end,
        )
    elif view == "day":
        period_start = selected_date
        period_end = selected_date + timedelta(days=1)
        period_label = selected_date.strftime("%d.%m.%Y")
        query = query.where(
            WorkOrder.work_date >= period_start,
            WorkOrder.work_date < period_end,
        )
    else:  # view == "month"
        try:
            period_start = date(year, month, 1)
        except ValueError:
            year, month = today.year, today.month
            period_start = date(year, month, 1)
        period_end = date(year + (month == 12), month % 12 + 1, 1)
        period_label = f"{MONTHS[month - 1][1]} {year}"
        query = query.where(
            WorkOrder.work_date >= period_start,
            WorkOrder.work_date < period_end,
        )

    if search:
        query = query.where(
            db.or_(
                tr_contains(Party.name, search),
                tr_contains(WorkOrder.patient_name, search),
                tr_contains(WorkOrder.apparatus_type, search),
                tr_contains(WorkOrder.extra_addons, search),
                tr_contains(WorkOrder.notes, search),
            )
        )

    sort = request_args.get("sirala", "-tarih")
    columns = {
        "tarih": WorkOrder.work_date,
        "doktor": tr_order(Party.name),
        "hasta": tr_order(WorkOrder.patient_name),
        "tutar": WorkOrder.total_price,
    }
    column = columns.get(str(sort).lstrip("-"), WorkOrder.work_date)
    query = query.order_by(column.desc() if str(sort).startswith("-") else column.asc(), WorkOrder.id.desc())
    from app.services.vat_service import work_order_vat as _vat, vat_sql

    totals = db.session.execute(
        query.order_by(None).with_only_columns(
            db.func.count(WorkOrder.id),
            db.func.coalesce(db.func.sum(WorkOrder.total_price), 0),
            db.func.coalesce(db.func.sum(vat_sql()), 0),
            db.func.count(db.distinct(WorkOrder.party_id)),
        )
    ).one()
    total_count = totals[0]
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    page = min(page, total_pages)
    all_work_orders = list(
        db.session.scalars(query if for_export else query.limit(per_page).offset((page - 1) * per_page))
    )
    work_orders = all_work_orders[:per_page] if for_export else all_work_orders

    day_groups: list[dict] = []
    for wo in work_orders:
        vat = _vat(wo)
        row = {"wo": wo, "lines": line_items(wo), "vat": vat, "gross": money(wo.total_price + vat)}
        if not day_groups or day_groups[-1]["date"] != wo.work_date:
            day_groups.append({"date": wo.work_date, "rows": [], "total": Decimal("0.00")})
        day_groups[-1]["rows"].append(row)
        day_groups[-1]["total"] = money(day_groups[-1]["total"] + row["gross"])

    period_net = money(totals[1])
    previous_period_total = None
    if view == "month" and not search:
        prev_start = date(prev_nav_year, prev_nav_month, 1)
        previous_period_total = money(
            db.session.execute(
                db.select(db.func.coalesce(db.func.sum(WorkOrder.total_price), 0))
                .join(Party, WorkOrder.party_id == Party.id)
                .where(Party.is_active.is_(True), WorkOrder.work_date >= prev_start, WorkOrder.work_date < period_start)
            ).scalar()
            or 0
        )
    period_vat = money(totals[2])

    return {
        "work_orders": work_orders,
        "all_work_orders": all_work_orders,
        "total_work_orders_count": total_count,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "view": view,
        "selected_date": selected_date,
        "year": year,
        "month": month,
        "months": MONTHS,
        "years": list(range(today.year - 3, today.year + 2)),
        "period_label": period_label,
        "search": search,
        "doctor_count": totals[3],
        "period_total": period_net,
        "period_vat": period_vat,
        "previous_period_total": previous_period_total,
        "period_gross": money(period_net + period_vat),
        "day_groups": day_groups,
        "today": today,
        "previous_date": previous_date,
        "next_date": next_date,
        "previous_month": prev_nav_month,
        "previous_year": prev_nav_year,
        "next_month": next_nav_month,
        "next_year": next_nav_year,
    }


@work_orders_bp.route("/work-orders", strict_slashes=False)
@login_required
@permissions_required("clinical.view")
def list_work_orders():
    """Operational ledger for all doctors' work orders with daily/monthly/yearly/all views."""
    data = _resolve_work_order_query(request.args)
    return render_template("work_orders/list.html", **data)


@work_orders_bp.route("/work-orders/export.xlsx")
@login_required
@permissions_required("clinical.view")
def export_work_orders_xlsx():
    """Export filtered work orders as an Excel (.xlsx) file."""
    import io
    import json
    from openpyxl import Workbook
    from openpyxl.styles import Font

    data = _resolve_work_order_query(request.args, for_export=True)
    rows = data.get("all_work_orders", data["work_orders"])
    wb = Workbook()
    ws = wb.active
    ws.title = "İş Emirleri"

    headers = [
        "Tarih",
        "Doktor",
        "Hasta",
        "Aparey",
        "Ekstra",
        "Tamir/Garanti",
        "Aparey Ücreti (₺)",
        "Ekstra Ücreti (₺)",
        "Toplam (₺)",
        "Notlar",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    def _fmt_json_items(raw: str | None) -> str:
        if not raw:
            return ""
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return ", ".join(
                    item.get("name", str(item)) if isinstance(item, dict) else str(item) for item in parsed
                )
        except Exception:
            pass
        return str(raw)

    for wo in rows:
        ws.append(
            [
                wo.work_date.strftime("%d.%m.%Y"),
                wo.party.display_name if wo.party else "",
                wo.patient_name,
                _fmt_json_items(wo.apparatus_type),
                _fmt_json_items(wo.extra_addons),
                "Evet" if getattr(wo, "is_remake", False) else "Hayır",
                float(wo.apparatus_price or 0),
                float(wo.extra_price or 0),
                float(wo.total_price or 0),
                wo.notes or "",
            ]
        )

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    filename = f"is_emirleri_{data['view']}_{data['year']}.xlsx"
    return send_file(
        out,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


@work_orders_bp.route("/work-orders/pdf", strict_slashes=False)
@login_required
@permissions_required("clinical.view")
def export_work_orders_pdf():
    """PDF export for filtered work orders."""
    data = _resolve_work_order_query(request.args, for_export=True)
    clinic = get_clinic_identity()

    pdf_bytes = generate_work_orders_pdf(
        clinic_name=clinic["clinic_name"],
        clinic_phone=clinic["clinic_phone"],
        clinic_email=clinic["clinic_email"],
        period_label=data["period_label"],
        work_orders=data.get("all_work_orders", data["work_orders"]),
        doctor_count=data["doctor_count"],
        period_total=data["period_total"],
    )

    filename = f"is_emirleri_{data['view']}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": content_disposition(filename)},
    )


_RETURN_FIELDS = (
    "return_to",
    "return_view",
    "return_date",
    "return_year",
    "return_month",
    "return_search",
    "return_url",
)


def _safe_return_url() -> str | None:
    """Listeden gelen işlem, kullanıcıyı tam olarak bulunduğu görünüme (defter/tablo, dönem, arama) döndürür."""
    url = (request.form.get("return_url") or "").strip()
    if url.startswith("/") and not url.startswith("//") and "\\" not in url:
        return url.rstrip("?")
    return None


def _active_dentist_choices() -> list[dict]:
    parties = (
        db.session.execute(
            db.select(Party)
            .where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True))
            .order_by(tr_order(Party.name))
        )
        .scalars()
        .all()
    )
    return [{"id": p.id, "name": p.display_name} for p in parties]


def _render_work_order_form(party, work_order=None, form_data=None, status=200):
    """Render the work order form; ``form_data`` refills it after a rejected submit."""
    if work_order:
        today = work_order.work_date.isoformat()
    else:
        today = parse_date(request.args.get("work_date", "")) or date.today()
        today = today.isoformat()
    return (
        render_template(
            "parties/work_order_form.html",
            party=party,
            work_order=work_order,
            form_data=form_data or {},
            dentists=[] if work_order else _active_dentist_choices(),
            today=today,
            ana_islemler_treatments=_get_treatments_by_category(TreatmentCategory.ANA_ISLEMLER),
            ekstra_islemler_treatments=_get_treatments_by_category(TreatmentCategory.EKSTRA_ISLEMLER),
            eur_to_try=_get_current_rate(),
            usd_to_try=get_latest_usd_rate() or 0,
        ),
        status,
    )


def _create_work_order_from_form(party):
    """Create a work order from the submitted form; keep the input on errors."""
    try:
        wo = PartyService.create_work_order(party.id, request.form)
    except (ValueError, PermissionError) as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return _render_work_order_form(party, form_data=request.form, status=422)

    if request.form.get("after_save") == "new":
        flash(f"{wo.patient_name} iş emri eklendi. Sıradaki işi girebilirsiniz.", "success")
        return_args = {key: request.form[key] for key in _RETURN_FIELDS if request.form.get(key)}
        return redirect(
            url_for(
                "work_orders.new_work_order",
                party_id=party.id,
                work_date=wo.work_date.isoformat(),
                **return_args,
            )
        )
    flash("İş emri başarıyla eklendi.", "success")
    return redirect(
        url_for(
            "parties.detail_party",
            party_id=party.id,
            year=wo.work_date.year,
            month=wo.work_date.month,
        )
    )


@work_orders_bp.route("/work-orders/new", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def new_work_order():
    """Work order form with the doctor chosen inside the form."""
    source = request.form if request.method == "POST" else request.args
    party_id = source.get("party_id", type=int)
    party = db.session.get(Party, party_id) if party_id else None
    if party is not None and (party.party_type != PartyType.DENTIST or not party.is_active):
        party = None

    if request.method == "POST":
        if party is None:
            flash("İş emri için bir doktor seçin.", "danger")
            return _render_work_order_form(None, form_data=request.form, status=422)
        return _create_work_order_from_form(party)

    return _render_work_order_form(party)


@work_orders_bp.route("/<int:party_id>/work-orders/add", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def add_work_order(party_id):
    party = PartyService.get_party_or_404(party_id)
    if request.method == "POST":
        return _create_work_order_from_form(party)
    return _render_work_order_form(party)


@work_orders_bp.route("/<int:party_id>/work-orders/<int:wo_id>/edit", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def edit_work_order(party_id, wo_id):
    party = PartyService.get_party_or_404(party_id)
    wo = PartyService.get_work_order_or_404(party_id, wo_id)

    if request.method == "POST":
        try:
            wo = PartyService.update_work_order(party_id, wo_id, request.form)
            flash("İş emri güncellendi.", "success")
            if _safe_return_url():
                return redirect(_safe_return_url())
            if request.form.get("return_to") == "work_orders":
                view = request.form.get("return_view", "day")
                if view == "month":
                    return redirect(
                        url_for(
                            "work_orders.list_work_orders",
                            view="month",
                            year=request.form.get("return_year", type=int),
                            month=request.form.get("return_month", type=int),
                            search=request.form.get("return_search", ""),
                        )
                    )
                return redirect(
                    url_for(
                        "work_orders.list_work_orders",
                        view="day",
                        date=request.form.get("return_date", ""),
                        search=request.form.get("return_search", ""),
                    )
                )
            if request.form.get("return_to") == "party_detail":
                return redirect(
                    url_for(
                        "parties.detail_party",
                        party_id=party.id,
                        view=request.form.get("return_view", "month"),
                        year=request.form.get("return_year", type=int),
                        month=request.form.get("return_month", type=int),
                        search=request.form.get("return_search", ""),
                    )
                )
            return redirect(url_for("parties.detail_party", party_id=party.id))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            wo = PartyService.get_work_order_or_404(party_id, wo_id)
            return _render_work_order_form(party, work_order=wo, form_data=request.form, status=422)
        except PermissionError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("parties.detail_party", party_id=party.id))

    return _render_work_order_form(party, work_order=wo)


@work_orders_bp.route("/<int:party_id>/work-orders/<int:wo_id>/delete", methods=["POST"])
@login_required
@permissions_required("clinical.delete")
def delete_work_order(party_id, wo_id):
    import time

    from flask import session

    wo = PartyService.get_work_order_or_404(party_id, wo_id)
    snapshot = {
        "party_id": wo.party_id,
        "work_date": wo.work_date.isoformat(),
        "patient_name": wo.patient_name,
        "apparatus_type": wo.apparatus_type,
        "extra_addons": wo.extra_addons,
        "apparatus_price": str(wo.apparatus_price),
        "extra_price": str(wo.extra_price),
        "total_price": str(wo.total_price),
        "exchange_rate_applied": str(wo.exchange_rate_applied) if wo.exchange_rate_applied is not None else None,
        "notes": wo.notes,
        "is_remake": bool(wo.is_remake),
        "eur_rate_applied": str(wo.eur_rate_applied) if wo.eur_rate_applied else None,
        "usd_rate_applied": str(wo.usd_rate_applied) if wo.usd_rate_applied else None,
        "line_items_json": wo.line_items_json,
        "expires": time.time() + UNDO_SECONDS,
    }
    try:
        PartyService.delete_work_order(party_id, wo_id)
        session["undo_work_order"] = snapshot
        flash(f"{snapshot['patient_name']} iş emri silindi.", "undo")
    except PermissionError as exc:
        flash(str(exc), "danger")

    back = _safe_return_url()
    if back:
        return redirect(back)
    if request.form.get("return_to") == "work_orders":
        view = request.form.get("return_view", "day")
        if view == "month":
            return redirect(
                url_for(
                    "work_orders.list_work_orders",
                    view="month",
                    year=request.form.get("return_year", type=int),
                    month=request.form.get("return_month", type=int),
                    search=request.form.get("return_search", ""),
                )
            )
        return redirect(
            url_for(
                "work_orders.list_work_orders",
                view="day",
                date=request.form.get("return_date", ""),
                search=request.form.get("return_search", ""),
            )
        )
    return redirect(url_for("parties.detail_party", party_id=party_id))


UNDO_SECONDS = 30


@work_orders_bp.route("/work-orders/undo-delete", methods=["POST"])
@login_required
@permissions_required("clinical.edit")
def undo_delete_work_order():
    """Az önce silinen iş emrini geri getir (30 sn içinde, bir kez)."""
    import time

    from flask import session

    snapshot = session.pop("undo_work_order", None)
    target = request.form.get("next") or ""
    if not target.startswith("/") or target.startswith("//"):
        target = url_for("work_orders.list_work_orders")
    if not snapshot or snapshot.get("expires", 0) < time.time():
        flash("Geri alma süresi doldu.", "info")
        return redirect(target)
    party = db.session.get(Party, snapshot["party_id"])
    work_date = parse_date(snapshot["work_date"])
    if party is None or work_date is None:
        flash("İş emri geri getirilemedi.", "danger")
        return redirect(target)
    if PartyService.is_period_locked(party.id, work_date.year, work_date.month):
        flash("Bu dönemde artık tahsilat hareketi var; iş emri geri getirilemedi.", "danger")
        return redirect(target)
    rate = snapshot.get("exchange_rate_applied")
    db.session.add(
        WorkOrder(
            party_id=party.id,
            work_date=work_date,
            patient_name=snapshot["patient_name"],
            apparatus_type=snapshot["apparatus_type"],
            extra_addons=snapshot["extra_addons"],
            apparatus_price=Decimal(snapshot["apparatus_price"]),
            extra_price=Decimal(snapshot["extra_price"]),
            total_price=Decimal(snapshot["total_price"]),
            exchange_rate_applied=Decimal(rate) if rate else None,
            notes=snapshot["notes"],
            is_remake=snapshot["is_remake"],
            eur_rate_applied=Decimal(snapshot["eur_rate_applied"]) if snapshot.get("eur_rate_applied") else None,
            usd_rate_applied=Decimal(snapshot["usd_rate_applied"]) if snapshot.get("usd_rate_applied") else None,
            line_items_json=snapshot.get("line_items_json"),
        )
    )
    db.session.flush()
    PartyService._refresh_period_summary(party, work_date.year, work_date.month)
    db.session.commit()
    flash(f"{snapshot['patient_name']} iş emri geri getirildi.", "success")
    return redirect(target)


@work_orders_bp.get("/<int:party_id>/work-orders/<int:wo_id>/copy")
@login_required
@permissions_required("clinical.edit")
def copy_work_order(party_id, wo_id):
    """İşlemleri yeni forma kopyalar; yeni hasta girilip onaylanana kadar kayıt yoktur."""
    party = PartyService.get_party_or_404(party_id)
    source = PartyService.get_work_order_or_404(party_id, wo_id)
    if not party.is_active:
        flash("Pasif doktora yeni iş emri eklenemez.", "danger")
        return redirect(url_for("parties.detail_party", party_id=party_id))
    form_data = {
        key: getattr(source, key) if getattr(source, key) is not None else ""
        for key in ("apparatus_type", "extra_addons", "apparatus_price", "extra_price")
    }
    form_data.update(patient_name="", work_date=date.today().isoformat(), is_remake=source.is_remake)
    return _render_work_order_form(party, form_data=form_data)


@work_orders_bp.post("/work-orders/selected.xlsx")
@login_required
@permissions_required("clinical.view")
def export_selected_work_orders():
    import io
    from openpyxl import Workbook
    from app.services.validation_service import neutralize_formula_prefix

    ids = {int(value) for value in request.form.getlist("selected") if value.isdigit()}
    if not ids or len(ids) > 250:
        flash("1–250 iş emri seçin.", "danger")
        return redirect(url_for("work_orders.list_work_orders"))
    rows = list(
        db.session.scalars(
            db.select(WorkOrder).where(WorkOrder.id.in_(ids)).order_by(WorkOrder.work_date, WorkOrder.id)
        )
    )
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "İş emirleri"
    sheet.append(["Tarih", "Doktor", "Hasta", "İşlemler", "Tutar (TL)"])
    for wo in rows:
        sheet.append(
            [
                wo.work_date.isoformat(),
                neutralize_formula_prefix(wo.party.name),
                neutralize_formula_prefix(wo.patient_name),
                neutralize_formula_prefix(", ".join(line.name for line in line_items(wo))),
                str(wo.total_price),
            ]
        )
    sheet.append(["Bilgilendirme amaçlıdır; resmi fatura değildir."])
    out = io.BytesIO()
    workbook.save(out)
    workbook.close()
    return Response(
        out.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": content_disposition("secili_is_emirleri.xlsx", download=True)},
    )
