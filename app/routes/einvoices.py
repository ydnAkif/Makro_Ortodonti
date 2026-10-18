"""Faturalanacaklar: yalnız hazırlık. Gerçek sağlayıcı bağlantısı yoktur."""

from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.authz import permissions_required
from app.constants import MONTHS
from app.extensions import db
from app.models.models import EInvoiceDocument, Makbuz, Party, PartyType
from app.services.einvoice_service import missing_invoice_fields, prepare_document, preparation_is_current
from app.services.validation_service import month_arg, year_arg


einvoices_bp = Blueprint("einvoices", __name__)


@einvoices_bp.get("/")
@login_required
@permissions_required("billing.view")
def index():
    today = date.today()
    year = request.args.get("year", today.year, type=year_arg)
    month = request.args.get("month", today.month, type=month_arg)
    summaries = list(
        db.session.scalars(
            db.select(Makbuz)
            .join(Party)
            .where(
                Party.party_type == PartyType.DENTIST,
                Party.applies_kdv.is_(True),
                Makbuz.year == year,
                Makbuz.month == month,
                Makbuz.subtotal > 0,
            )
            .order_by(Party.name)
        )
    )
    rows = [{"summary": m, "missing": missing_invoice_fields(m.party)} for m in summaries]
    documents = {
        d.makbuz_id: d
        for d in db.session.scalars(
            db.select(EInvoiceDocument).where(EInvoiceDocument.makbuz_id.in_([m.id for m in summaries]))
        )
    }
    for row in rows:
        doc = documents.get(row["summary"].id)
        row["stale"] = bool(
            doc and doc.status in ("prepared", "stale") and not preparation_is_current(doc, row["summary"])
        )
    return render_template(
        "einvoices/index.html", rows=rows, documents=documents, year=year, month=month, months=MONTHS
    )


@einvoices_bp.post("/<int:makbuz_id>/prepare")
@login_required
@permissions_required("settings.manage")
def prepare(makbuz_id):
    summary = db.get_or_404(Makbuz, makbuz_id)
    try:
        prepare_document(summary)
        db.session.commit()
        flash("Hazırlık kaydedildi. Resmi fatura düzenlenmedi; entegratöre gönderim yapılmadı.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("einvoices.index", year=summary.year, month=summary.month))
