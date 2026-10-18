import logging
from zipfile import BadZipFile

from flask import Blueprint, render_template, redirect, url_for, flash, request, Response, send_file
from flask_login import login_required
from datetime import date, timedelta
from decimal import Decimal

from app.extensions import db
from app.services.validation_service import month_arg, year_arg
from app.services.http_utils import content_disposition
from app.models.models import Party, PartyType, WorkOrder, Treatment, TreatmentCategory, ExchangeRate, Makbuz, money
from app.authz import permissions_required
from app.services.party_service import PartyService
from app.services.search_service import tr_contains, tr_order, tr_fold, tr_equals
from app.services.validation_service import normalize_display_name, neutralize_formula_prefix, parse_date
from app.services.exchange_service import get_latest_usd_rate
from app.services.reports_pdf_service import generate_work_orders_pdf
from app.services.settings_service import get_clinic_identity
from app.constants import MONTHS, VAT_RATE
from app.services.work_order_items import line_items
from app.services.formatting import format_tl

logger = logging.getLogger(__name__)
parties_bp = Blueprint("parties", __name__)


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
        from app.services.makbuz_account_service import party_balance

        candidates = db.session.execute(query).scalars().all()
        debtor_ids = [party.id for party in candidates if party_balance(party) > 0]
        query = query.where(Party.id.in_(debtor_ids or [-1]))

    if request.args.get("eksik") == "1":

        def _blank(column):
            return db.or_(column.is_(None), db.func.trim(column) == "")

        query = query.where(
            db.or_(
                _blank(Party.phone),
                db.and_(
                    Party.applies_kdv.is_(True),
                    db.or_(_blank(Party.email), _blank(Party.tax_id), _blank(Party.tax_office)),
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

    query = query.order_by(tr_order(Party.name))
    pagination = db.paginate(
        query, page=max(request.args.get("page", 1, type=int), 1), per_page=25, max_per_page=100, error_out=False
    )
    parties = pagination.items

    page_party_ids = [p.id for p in parties]
    kasa_by_party: dict[int, dict] = {}

    if page_party_ids:
        all_makbuzlar = db.session.execute(db.select(Makbuz).where(Makbuz.party_id.in_(page_party_ids))).scalars().all()

        makbuzlar_by_party: dict[int, list[Makbuz]] = {}
        for m in all_makbuzlar:
            makbuzlar_by_party.setdefault(m.party_id, []).append(m)

        for p in parties:
            party_makbuzlar = makbuzlar_by_party.get(p.id, [])
            financial_makbuzlar = [m for m in party_makbuzlar if m.affects_balance]
            prev_bal = p.previous_balance_outstanding
            # Açık bakiye gerçek açık dönemlerden hesaplanır. Tahsilatı toplam
            # iş hacminden çıkarmak, devreden borca ayrılan fazla ödemeyi ikinci
            # kez düşürüp negatif bakiye üretiyordu.
            total_balance = money(
                sum(
                    (m.outstanding_amount for m in financial_makbuzlar),
                    Decimal("0.00"),
                )
                + prev_bal
            )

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


def _resolve_work_order_query(request_args):
    """Helper to parse work order list filters and return period data & query results."""
    today = date.today()
    view = request_args.get("view", "month")
    if view not in ("day", "month", "year", "all"):
        view = "month"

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

    all_work_orders = (
        db.session.execute(query.order_by(WorkOrder.work_date.desc(), WorkOrder.id.desc())).scalars().all()
    )
    total_count = len(all_work_orders)
    total_pages = max(1, (total_count + per_page - 1) // per_page)
    page = min(page, total_pages)
    work_orders = all_work_orders[(page - 1) * per_page : page * per_page]

    def _vat(wo: WorkOrder) -> Decimal:
        # Satır KDV'si bilgi amaçlıdır; özetteki KDV aylık ara toplamdan hesaplanır.
        if wo.party and wo.party.applies_kdv:
            return money(wo.total_price * VAT_RATE / Decimal("100"))
        return Decimal("0.00")

    day_groups: list[dict] = []
    for wo in work_orders:
        vat = _vat(wo)
        row = {"wo": wo, "lines": line_items(wo), "vat": vat, "gross": money(wo.total_price + vat)}
        if not day_groups or day_groups[-1]["date"] != wo.work_date:
            day_groups.append({"date": wo.work_date, "rows": [], "total": Decimal("0.00")})
        day_groups[-1]["rows"].append(row)
        day_groups[-1]["total"] = money(day_groups[-1]["total"] + row["gross"])

    period_net = money(sum((wo.total_price for wo in all_work_orders), Decimal("0.00")))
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
    period_vat = money(sum((_vat(wo) for wo in all_work_orders), Decimal("0.00")))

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
        "doctor_count": len({wo.party_id for wo in all_work_orders}),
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


@parties_bp.route("/work-orders", strict_slashes=False)
@login_required
@permissions_required("clinical.view")
def list_work_orders():
    """Operational ledger for all doctors' work orders with daily/monthly/yearly/all views."""
    data = _resolve_work_order_query(request.args)
    return render_template("work_orders/list.html", **data)


@parties_bp.route("/work-orders/export.xlsx")
@login_required
@permissions_required("clinical.view")
def export_work_orders_xlsx():
    """Export filtered work orders as an Excel (.xlsx) file."""
    import io
    import json
    from openpyxl import Workbook
    from openpyxl.styles import Font

    data = _resolve_work_order_query(request.args)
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


@parties_bp.route("/work-orders/pdf", strict_slashes=False)
@login_required
@permissions_required("clinical.view")
def export_work_orders_pdf():
    """PDF export for filtered work orders."""
    data = _resolve_work_order_query(request.args)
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


@parties_bp.route("/import", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def import_parties():
    """Diş hekimlerini Excel dosyasından toplu içe aktar (A: Ad, B: Telefon, C: E-posta, D: Adres, E: Vergi/TC No, F: Not)."""
    if request.method == "POST":
        file = request.files.get("file")
        if not file:
            flash("Dosya seçilmedi.", "danger")
            return redirect(url_for("parties.import_parties"))

        filename = (file.filename or "").lower()
        if not (filename.endswith(".xlsx") or filename.endswith(".xls")):
            flash("Yalnızca .xlsx veya .xls dosyaları desteklenir.", "danger")
            return redirect(url_for("parties.import_parties"))

        try:
            import io
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(file.read()), read_only=True, data_only=True)
            ws = wb.active
            added, updated, skipped = 0, 0, 0

            def _text(value, limit):
                return str(value).strip()[:limit] if value is not None and str(value).strip() else None

            for row in ws.iter_rows(min_row=2, values_only=True):
                name = _text(row[0] if row else None, 200)
                if not name:
                    skipped += 1
                    continue
                name = normalize_display_name(neutralize_formula_prefix(name))
                phone = _text(row[1] if len(row) > 1 else None, 20)
                email = _text(row[2] if len(row) > 2 else None, 200)
                address = neutralize_formula_prefix(_text(row[3] if len(row) > 3 else None, 2000))
                tax_id = _text(row[4] if len(row) > 4 else None, 50)
                notes = neutralize_formula_prefix(_text(row[5] if len(row) > 5 else None, 2000))

                # Yalnızca isimle eşleştir (Türkçe duyarlı): aynı telefonu paylaşan
                # farklı isimli kayıtlar (ör. iki şubeli klinik) ayrı satır kalmalı.
                existing = (
                    db.session.execute(
                        db.select(Party).where(
                            Party.party_type == PartyType.DENTIST,
                            tr_equals(Party.name, name),
                        )
                    )
                    .scalars()
                    .first()
                )

                if existing:
                    existing.name = name
                    existing.phone = phone or existing.phone
                    existing.email = email or existing.email
                    existing.address = address or existing.address
                    existing.tax_id = tax_id or existing.tax_id
                    existing.notes = notes or existing.notes
                    existing.is_active = True
                    updated += 1
                else:
                    db.session.add(
                        Party(
                            party_type=PartyType.DENTIST,
                            name=name,
                            phone=phone,
                            email=email,
                            address=address,
                            tax_id=tax_id,
                            notes=notes,
                            is_active=True,
                        )
                    )
                    added += 1

            db.session.commit()
            wb.close()
            flash(f"İçe aktarma tamamlandı: {added} yeni, {updated} güncellendi, {skipped} atlandı.", "success")
            return redirect(url_for("parties.list_parties"))
        except (KeyError, IndexError, ValueError, OSError, BadZipFile) as exc:
            db.session.rollback()
            logger.warning("Hekim içe aktarma: dosya okunamadı: %s", exc)
            flash(
                "Dosya okunamadı. Geçerli bir .xlsx dosyası olduğundan ve beklenen sütun düzenine "
                "sahip olduğundan emin olun.",
                "danger",
            )
            return redirect(url_for("parties.import_parties"))
        except Exception:
            db.session.rollback()
            logger.exception("Hekim içe aktarma sırasında beklenmeyen hata")
            flash("İçe aktarma sırasında beklenmeyen bir hata oluştu.", "danger")
            return redirect(url_for("parties.import_parties"))

    return render_template("parties/import.html")


def _migration_upload_path(token: str):
    import os
    import tempfile

    if not token or not all(ch in "0123456789abcdef" for ch in token) or len(token) != 32:
        return None
    return os.path.join(tempfile.gettempdir(), f"makro_gecis_{token}.xlsx")


@parties_bp.route("/gecis-aktarimi", methods=["GET", "POST"])
@login_required
@permissions_required("settings.manage")
def migration_import():
    """Go-live: sahibin Excel'inden iş emirleri ve devreden borçlar (önizleme → onay)."""
    import os
    import secrets

    from flask import session

    from app.services.migration_import_service import apply_plan, build_plan

    if request.method == "GET":
        return render_template("parties/migration_import.html", plan=None)

    action = request.form.get("action", "preview")
    create_missing = request.form.get("create_missing") == "on"
    if action == "preview":
        file = request.files.get("file")
        if not file or not (file.filename or "").lower().endswith(".xlsx"):
            flash("Bir .xlsx dosyası seçin.", "danger")
            return redirect(url_for("parties.migration_import"))
        content = file.read()
        try:
            plan = build_plan(content, create_missing_doctors=create_missing)
        except (KeyError, ValueError, OSError, BadZipFile) as exc:
            logger.warning("Geçiş aktarımı: dosya okunamadı: %s", exc)
            flash("Dosya okunamadı. Geçerli bir .xlsx dosyası seçin.", "danger")
            return redirect(url_for("parties.migration_import"))
        token = secrets.token_hex(16)
        path = _migration_upload_path(token) or ""
        with open(path, "wb") as handle:
            handle.write(content)
        session["migration_token"] = token
        return render_template(
            "parties/migration_import.html",
            plan=plan,
            token=token,
            create_missing=create_missing,
            filename=file.filename,
        )

    token = request.form.get("token", "")
    path = _migration_upload_path(token)
    if path is None or token != session.get("migration_token") or not os.path.exists(path):
        flash("Önizleme süresi doldu; dosyayı yeniden yükleyin.", "danger")
        return redirect(url_for("parties.migration_import"))
    try:
        with open(path, "rb") as handle:
            plan = build_plan(handle.read(), create_missing_doctors=create_missing)
        result = apply_plan(plan)
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("parties.migration_import"))
    finally:
        session.pop("migration_token", None)
        try:
            os.remove(path)
        except OSError:
            pass
    flash(
        f"Aktarım tamamlandı: {result['work_orders']} iş emri, {result['openings']} devreden borç, "
        f"{result['doctors']} yeni doktor. {result['periods']} aylık özet güncellendi.",
        "success",
    )
    return redirect(url_for("parties.list_parties"))


@parties_bp.route("/gecis-aktarimi/sablon.xlsx")
@login_required
@permissions_required("settings.manage")
def migration_template():
    from app.services.migration_import_service import template_workbook

    return Response(
        template_workbook(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": content_disposition("gecis_aktarimi_sablonu.xlsx", download=True)},
    )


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
                "url": url_for("parties.edit_work_order", party_id=party.id, wo_id=wo.id),
            }
        )
    for receipt in db.session.execute(
        db.select(Receipt).where(Receipt.party_id == party.id).order_by(Receipt.id.desc()).limit(limit)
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
    period_collected = money(sum((m.collected_amount for m in period_summaries), Decimal("0.00")))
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

    timeline = _party_timeline(party)
    return render_template(
        "parties/detail.html",
        timeline=timeline,
        party=party,
        portal_user=portal_user,
        account_outstanding=account_outstanding,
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
    monthly_totals = []
    for m in range(1, 13):
        month_wos = [wo for wo in year_work_orders if wo.work_date.month == m]
        month_total = sum((wo.total_price for wo in month_wos), Decimal("0.00"))
        month_makbuz = db.session.execute(
            db.select(Makbuz).where(
                Makbuz.party_id == party_id,
                Makbuz.year == year,
                Makbuz.month == m,
            )
        ).scalar_one_or_none()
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


_RETURN_FIELDS = ("return_to", "return_view", "return_date", "return_year", "return_month", "return_search")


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
                "parties.new_work_order",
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


@parties_bp.route("/work-orders/new", methods=["GET", "POST"])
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


@parties_bp.route("/<int:party_id>/work-orders/add", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def add_work_order(party_id):
    party = PartyService.get_party_or_404(party_id)
    if request.method == "POST":
        return _create_work_order_from_form(party)
    return _render_work_order_form(party)


@parties_bp.route("/<int:party_id>/work-orders/<int:wo_id>/edit", methods=["GET", "POST"])
@login_required
@permissions_required("clinical.edit")
def edit_work_order(party_id, wo_id):
    party = PartyService.get_party_or_404(party_id)
    wo = PartyService.get_work_order_or_404(party_id, wo_id)

    if request.method == "POST":
        try:
            wo = PartyService.update_work_order(party_id, wo_id, request.form)
            flash("İş emri güncellendi.", "success")
            if request.form.get("return_to") == "work_orders":
                view = request.form.get("return_view", "day")
                if view == "month":
                    return redirect(
                        url_for(
                            "parties.list_work_orders",
                            view="month",
                            year=request.form.get("return_year", type=int),
                            month=request.form.get("return_month", type=int),
                            search=request.form.get("return_search", ""),
                        )
                    )
                return redirect(
                    url_for(
                        "parties.list_work_orders",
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


@parties_bp.route("/<int:party_id>/work-orders/<int:wo_id>/delete", methods=["POST"])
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
        "expires": time.time() + UNDO_SECONDS,
    }
    try:
        PartyService.delete_work_order(party_id, wo_id)
        session["undo_work_order"] = snapshot
        flash(f"{snapshot['patient_name']} iş emri silindi.", "undo")
    except PermissionError as exc:
        flash(str(exc), "danger")

    if request.form.get("return_to") == "work_orders":
        view = request.form.get("return_view", "day")
        if view == "month":
            return redirect(
                url_for(
                    "parties.list_work_orders",
                    view="month",
                    year=request.form.get("return_year", type=int),
                    month=request.form.get("return_month", type=int),
                    search=request.form.get("return_search", ""),
                )
            )
        return redirect(
            url_for(
                "parties.list_work_orders",
                view="day",
                date=request.form.get("return_date", ""),
                search=request.form.get("return_search", ""),
            )
        )
    return redirect(url_for("parties.detail_party", party_id=party_id))


UNDO_SECONDS = 30


@parties_bp.route("/work-orders/undo-delete", methods=["POST"])
@login_required
@permissions_required("clinical.edit")
def undo_delete_work_order():
    """Az önce silinen iş emrini geri getir (30 sn içinde, bir kez)."""
    import time

    from flask import session

    snapshot = session.pop("undo_work_order", None)
    target = request.form.get("next") or ""
    if not target.startswith("/") or target.startswith("//"):
        target = url_for("parties.list_work_orders")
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
        )
    )
    db.session.flush()
    PartyService._refresh_period_summary(party, work_date.year, work_date.month)
    db.session.commit()
    flash(f"{snapshot['patient_name']} iş emri geri getirildi.", "success")
    return redirect(target)


def _ledger_from_request(party: Party):
    from app.services.ledger_service import build_ledger, resolve_range

    start, end, preset = resolve_range(
        request.values.get("preset"),
        parse_date(request.values.get("start", "")),
        parse_date(request.values.get("end", "")),
        date.today(),
    )
    return build_ledger(party, start, end), preset


@parties_bp.route("/<int:party_id>/ledger")
@login_required
@permissions_required("billing.view")
def party_ledger(party_id):
    """Doktor cari ekstresi: borç/alacak hareketleri ve yürüyen bakiye."""
    from app.services.ledger_service import PRESETS

    party = db.get_or_404(Party, party_id)
    ledger, preset = _ledger_from_request(party)
    from app.services.makbuz_account_service import party_balance

    return render_template(
        "parties/ledger.html",
        party=party,
        ledger=ledger,
        preset=preset,
        presets=PRESETS,
        current_balance=party_balance(party),
    )


@parties_bp.route("/<int:party_id>/ledger.pdf")
@login_required
@permissions_required("billing.view")
def party_ledger_pdf(party_id):
    from app.services.document_pdf_service import generate_ledger_pdf
    from app.services.http_utils import pdf_response

    party = db.get_or_404(Party, party_id)
    ledger, _preset = _ledger_from_request(party)
    filename = f"cari_ekstre_{party.name}_{ledger.start:%Y%m%d}_{ledger.end:%Y%m%d}.pdf"
    return pdf_response(generate_ledger_pdf(ledger), filename, download=bool(request.args.get("download")))


@parties_bp.route("/<int:party_id>/ledger/send", methods=["POST"])
@login_required
@permissions_required("messaging.use")
def send_party_ledger(party_id):
    from app.services.document_pdf_service import generate_ledger_pdf
    from app.services.http_utils import ascii_filename
    from app.services.ledger_service import ledger_caption
    from app.services.whatsapp_service import WhatsAppService

    party = db.get_or_404(Party, party_id)
    ledger, preset = _ledger_from_request(party)
    back = url_for(
        "parties.party_ledger",
        party_id=party.id,
        preset=preset if preset != "custom" else None,
        start=ledger.start.isoformat() if preset == "custom" else None,
        end=ledger.end.isoformat() if preset == "custom" else None,
    )
    if not party.phone:
        flash("Doktorun telefon numarası kayıtlı değil.", "danger")
        return redirect(back)

    result = WhatsAppService.send_document(
        party.phone,
        generate_ledger_pdf(ledger),
        ascii_filename(f"cari_ekstre_{party.name}_{ledger.end:%Y%m%d}.pdf"),
        caption=ledger_caption(ledger),
    )
    flash(
        "Cari ekstre WhatsApp ile gönderildi." if result["success"] else result["message"],
        "success" if result["success"] else "danger",
    )
    return redirect(back)
