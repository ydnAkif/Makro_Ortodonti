from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, make_response
from flask_login import login_required
from datetime import date
from decimal import Decimal

from app.extensions import db
from app.services.validation_service import month_arg, year_arg
from app.services.http_utils import content_disposition
from app.models.models import Party, Makbuz, MakbuzSendLog
from app.authz import permissions_required
from app.services.validation_service import parse_date

makbuzlar_bp = Blueprint("makbuzlar", __name__)

from app.constants import MONTHS, VAT_RATE
from app.services.makbuz_send_queue import send_makbuz_via_whatsapp
from app.services.makbuz_service import STATUS_LABELS, get_work_orders_for_period, resolve_makbuzlar_query
from app.services.makbuz_service import generate_makbuz as generate_makbuz_service
from app.services.formatting import format_tl


def _parse_vat_form(prefix: str = "") -> tuple[bool, Decimal]:
    vat_applied = request.form.get(f"{prefix}vat_applied") in ("on", "true", "1")
    return vat_applied, VAT_RATE if vat_applied else Decimal("0.00")


@makbuzlar_bp.route("/", strict_slashes=False)
@login_required
@permissions_required("billing.view")
def list_makbuzlar():
    data = resolve_makbuzlar_query(request.args)
    data["sending"] = request.args.get("sending") == "1"
    return render_template("makbuzlar/list.html", **data)


@makbuzlar_bp.route("/pdf", strict_slashes=False)
@login_required
@permissions_required("billing.view")
def export_makbuzlar_pdf():
    """Aylık hesap özeti listesini PDF olarak dışa aktar."""
    from flask import Response
    from app.services.reports_pdf_service import generate_makbuz_list_pdf
    from app.services.settings_service import get_clinic_identity

    data = resolve_makbuzlar_query(request.args)
    clinic = get_clinic_identity()
    export_doctors = data.get("all_doctors", data["doctors"])

    pdf_bytes = generate_makbuz_list_pdf(
        clinic_name=clinic["clinic_name"],
        clinic_phone=clinic["clinic_phone"],
        clinic_email=clinic["clinic_email"],
        period_label=data["period_label"],
        doctors=export_doctors,
        grand_total_price=data["grand_total_price"],
    )

    filename = f"aylik_hesap_ozetleri_{data['view']}_{data['period_label'].replace(' ', '_').lower()}.pdf"
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": content_disposition(filename)},
    )


@makbuzlar_bp.route("/export.xlsx", strict_slashes=False)
@login_required
@permissions_required("billing.view")
def export_makbuzlar_excel():
    """Aylık hesap özeti listesini Excel (.xlsx) olarak dışa aktar."""
    from io import BytesIO
    from flask import send_file
    import openpyxl

    data = resolve_makbuzlar_query(request.args)
    export_doctors = data.get("all_doctors", data["doctors"])

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hesap Özetleri"
    ws.append(
        [
            "Doktor",
            "Telefon",
            "İş Emri Sayısı",
            "Net İşler (TL)",
            "KDV (TL)",
            "Dönem Toplamı (TL)",
            "Devreden Borç (TL)",
            "Ödenen (TL)",
            "Kalan Net (TL)",
            "Kalan KDV (TL)",
            "Toplam Borç (TL)",
        ]
    )

    for d in export_doctors:
        party = d.get("party")
        ws.append(
            [
                party.display_name if party else "-",
                party.phone or "" if party else "",
                int(d.get("count", 0)),
                float(d.get("subtotal", 0)),
                float(d.get("vat_amount", 0)),
                float(d.get("grand_total", 0)),
                float(d.get("carried_over_balance", 0)),
                float(d.get("collected_amount", 0)),
                float(d.get("kalan_net", 0)),
                float(d.get("kalan_kdv", 0)),
                float(d.get("total_due", 0)),
            ]
        )

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"hesap_ozetleri_{data['view']}_{data['period_label'].replace(' ', '_').lower()}.xlsx"
    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )


@makbuzlar_bp.route("/<int:party_id>")
@login_required
@permissions_required("billing.view")
def detail_makbuz(party_id):
    party = db.get_or_404(Party, party_id)
    year = request.args.get("year", date.today().year, type=year_arg)
    month = request.args.get("month", date.today().month, type=month_arg)

    work_orders = get_work_orders_for_period(party_id, year, month)

    total_apparatus = sum((wo.apparatus_price for wo in work_orders), Decimal("0.00"))
    total_extra = sum((wo.extra_price for wo in work_orders), Decimal("0.00"))
    total_price = sum((wo.total_price for wo in work_orders), Decimal("0.00"))

    makbuz = db.session.execute(
        db.select(Makbuz).where(Makbuz.party_id == party_id, Makbuz.year == year, Makbuz.month == month)
    ).scalar_one_or_none()
    statement = None
    if makbuz:
        from app.services.makbuz_account_service import account_statement

        statement = account_statement(makbuz)
    import calendar

    from app.services.makbuz_account_service import received_between

    month_received = received_between(
        party_id, date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    )

    return render_template(
        "makbuzlar/detail.html",
        party=party,
        work_orders=work_orders,
        year=year,
        month=month,
        months=MONTHS,
        status_labels=STATUS_LABELS,
        makbuz=makbuz,
        statement=statement,
        month_received=month_received,
        total_apparatus=total_apparatus,
        total_extra=total_extra,
        total_price=total_price,
    )


@makbuzlar_bp.route("/<int:party_id>/generate", methods=["POST"])
@login_required
@permissions_required("billing.edit")
def generate_makbuz(party_id):
    year = request.form.get("year", date.today().year, type=year_arg)
    month = request.form.get("month", date.today().month, type=month_arg)
    vat_applied, vat_rate = _parse_vat_form()

    try:
        db.get_or_404(Party, party_id)
        makbuz = generate_makbuz_service(party_id, year, month, vat_applied=vat_applied, vat_rate=vat_rate)
        db.session.commit()
        flash(f"Aylık hesap özeti güncellendi: {format_tl(makbuz.grand_total)}", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")

    return redirect(url_for("makbuzlar.detail_makbuz", party_id=party_id, year=year, month=month))


@makbuzlar_bp.route("/<int:makbuz_id>/pdf")
@login_required
@permissions_required("billing.view")
def pdf_makbuz(makbuz_id):
    """Aylık hesap özetini göndermeden önce tarayıcıda önizle veya indir."""
    from app.services.makbuz_pdf_service import generate_makbuz_pdf

    makbuz = db.get_or_404(Makbuz, makbuz_id)
    work_orders = get_work_orders_for_period(makbuz.party_id, makbuz.year, makbuz.month)
    pdf_bytes = generate_makbuz_pdf(makbuz, work_orders)

    filename = f"aylik_hesap_ozeti_{makbuz.year}_{makbuz.month:02d}_{makbuz.party_id}.pdf"
    disposition = "attachment" if request.args.get("download") else "inline"
    response = make_response(pdf_bytes)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = content_disposition(filename, download=disposition == "attachment")
    return response


@makbuzlar_bp.route("/<int:makbuz_id>/send", methods=["POST"])
@login_required
@permissions_required("billing.edit")
def send_makbuz(makbuz_id):
    makbuz = db.get_or_404(Makbuz, makbuz_id)
    success, message = send_makbuz_via_whatsapp(makbuz.id)
    flash(message, "success" if success else "danger")
    if request.form.get("return_to") == "list":
        return redirect(
            url_for(
                "makbuzlar.list_makbuzlar",
                year=makbuz.year,
                month=makbuz.month,
            )
        )
    return redirect(url_for("makbuzlar.detail_makbuz", party_id=makbuz.party_id, year=makbuz.year, month=makbuz.month))


@makbuzlar_bp.route("/<int:makbuz_id>/send-email", methods=["POST"])
@login_required
@permissions_required("billing.edit")
def send_makbuz_email_route(makbuz_id):
    from app.services.email_service import send_makbuz_email

    makbuz = db.get_or_404(Makbuz, makbuz_id)
    success, message = send_makbuz_email(makbuz.id)
    flash(message, "success" if success else "danger")
    return redirect(url_for("makbuzlar.detail_makbuz", party_id=makbuz.party_id, year=makbuz.year, month=makbuz.month))


@makbuzlar_bp.route("/bulk-send", methods=["POST"])
@login_required
@permissions_required("billing.edit")
def bulk_send_makbuzlar():
    """Send the selected doctors' ready drafts as one background batch."""
    from app.services.makbuz_send_queue import MakbuzSendQueue

    year = request.form.get("year", date.today().year, type=year_arg)
    month = request.form.get("month", date.today().month, type=month_arg)
    party_ids = request.form.getlist("party_ids", type=int)

    if not party_ids:
        flash("Gönderilecek doktor seçilmedi.", "danger")
        return redirect(url_for("makbuzlar.list_makbuzlar", year=year, month=month))

    makbuz_ids = (
        db.session.execute(
            db.select(Makbuz.id).where(
                Makbuz.party_id.in_(party_ids),
                Makbuz.year == year,
                Makbuz.month == month,
                Makbuz.status == Makbuz.STATUS_DRAFT,
            )
        )
        .scalars()
        .all()
    )

    if not makbuz_ids:
        flash("Seçilen doktorlar için gönderilmeye hazır aylık özet yok.", "danger")
        return redirect(url_for("makbuzlar.list_makbuzlar", year=year, month=month))

    started, message = MakbuzSendQueue.start_batch(makbuz_ids)
    flash(message, "info" if started else "danger")
    if request.form.get("return_to") == "close":
        return redirect(url_for("makbuzlar.month_close", year=year, month=month, sending=1 if started else None))
    return redirect(
        url_for(
            "makbuzlar.list_makbuzlar",
            year=year,
            month=month,
            sending=1 if started else None,
        )
    )


def _default_close_period() -> tuple[int, int]:
    today = date.today()
    return (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)


@makbuzlar_bp.route("/kapanis")
@login_required
@permissions_required("billing.view")
def month_close():
    """Ay kapanışı: özetler, kontrol, gönderim ve başarısızları yeniden deneme."""
    from app.constants import MONTH_NAMES
    from app.services.month_close_service import month_close as build_month_close

    default_year, default_month = _default_close_period()
    year = request.args.get("year", default_year, type=year_arg)
    month = request.args.get("month", default_month, type=month_arg)
    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    return render_template(
        "makbuzlar/close.html",
        close=build_month_close(year, month),
        year=year,
        month=month,
        period_label=f"{MONTH_NAMES[month]} {year}",
        prev_period=(prev_year, prev_month),
        next_period=(next_year, next_month),
        sending=request.args.get("sending") == "1",
    )


@makbuzlar_bp.route("/kapanis/olustur", methods=["POST"])
@login_required
@permissions_required("billing.edit")
def month_close_generate():
    from app.services.month_close_service import generate_missing

    default_year, default_month = _default_close_period()
    year = request.form.get("year", default_year, type=year_arg)
    month = request.form.get("month", default_month, type=month_arg)
    try:
        created = generate_missing(year, month)
        flash(f"{created} doktor için aylık hesap özeti oluşturuldu.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("makbuzlar.month_close", year=year, month=month))


@makbuzlar_bp.route("/send-status")
@login_required
@permissions_required("billing.view")
def send_status():
    from app.services.makbuz_send_queue import MakbuzSendQueue

    return jsonify({"send_job": MakbuzSendQueue.current_job()})


@makbuzlar_bp.route("/<int:makbuz_id>/delete", methods=["POST"])
@login_required
@permissions_required("billing.delete_makbuz")
def delete_makbuz(makbuz_id):
    """Tahsilat hareketi bulunmayan tek bir aylık hesap özetini siler."""
    makbuz = db.get_or_404(Makbuz, makbuz_id)

    party_id = makbuz.party_id
    year = makbuz.year
    month = makbuz.month

    if makbuz.payment_entries or makbuz.collected_amount > 0:
        flash("Bu hesap özetinde tahsilat hareketi var. Silmek için önce tahsilat kaydını geri alın.", "danger")
        return redirect(url_for("makbuzlar.detail_makbuz", party_id=party_id, year=year, month=month))

    from app.models.models import EInvoiceDocument

    if db.session.scalar(db.select(EInvoiceDocument.id).where(EInvoiceDocument.makbuz_id == makbuz.id)):
        flash("e-Fatura hazırlığı bulunan hesap özeti silinemez.", "danger")
        return redirect(url_for("makbuzlar.list_makbuzlar"))
    db.session.execute(db.update(MakbuzSendLog).where(MakbuzSendLog.makbuz_id == makbuz_id).values(makbuz_id=None))
    db.session.delete(makbuz)
    db.session.commit()
    flash("Aylık hesap özeti silindi.", "warning")
    return redirect(url_for("makbuzlar.detail_makbuz", party_id=party_id, year=year, month=month))


@makbuzlar_bp.route("/api/exchange-rate")
@login_required
@permissions_required("billing.edit")
def get_exchange_rate_for_date():
    """Return the EUR/TRY rate for the requested date."""
    target_date = parse_date(request.args.get("date", ""))
    if not target_date:
        return jsonify({"error": "Geçersiz tarih"}), 400

    from app.services.exchange_service import get_rate_for_date

    rate = get_rate_for_date(target_date)
    if not rate:
        return jsonify({"error": "Bu tarih için kur bulunamadı"}), 404

    return jsonify(
        {
            "rate": float(rate.eur_to_try),
            "usd_rate": float(rate.usd_to_try) if rate.usd_to_try is not None else None,
            "rate_date": rate.rate_date.isoformat(),
            "display_date": rate.rate_date.strftime("%d.%m.%Y"),
            "source": rate.source,
        }
    )


@makbuzlar_bp.route("/fatura-listesi.xlsx")
@login_required
@permissions_required("billing.view")
def export_fatura_listesi_xlsx():
    """Faturalı (KDV'li) doktorların aylık fatura kalemlerini, herhangi bir fatura programına aktarılabilecek Excel (.xlsx) olarak indirir."""
    from flask import send_file
    from app.services.invoice_export_service import export_invoice_list_xlsx

    year = request.args.get("year", date.today().year, type=year_arg)
    month = request.args.get("month", date.today().month, type=month_arg)
    xlsx_buf = export_invoice_list_xlsx(year=year, month=month)
    filename = f"fatura_listesi_{year}_{month:02d}.xlsx"
    return send_file(
        xlsx_buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename,
    )
