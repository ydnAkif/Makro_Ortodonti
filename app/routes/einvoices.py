"""Faturalanacaklar: yalnız hazırlık. Gerçek sağlayıcı bağlantısı yoktur."""

from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.authz import permissions_required
from app.constants import MONTHS
from app.extensions import db
from app.models.models import EInvoiceDocument, Makbuz
from app.services.einvoice_service import (
    delete_receipt_draft,
    prepare_receipt_document,
    receipt_document,
    receipt_draft_is_current,
    receipt_split,
    delete_draft,
    AUTO_MODES,
    auto_mode,
    missing_invoice_fields,
    period_summaries,
    prepare_document,
    prepare_many,
    preparation_is_current,
)
from app.services.validation_service import month_arg, year_arg


einvoices_bp = Blueprint("einvoices", __name__)


@einvoices_bp.get("/")
@login_required
@permissions_required("billing.view")
def index():
    today = date.today()
    year = request.args.get("year", today.year, type=year_arg)
    month = request.args.get("month", today.month, type=month_arg)
    summaries = period_summaries(year, month)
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
    from app.models.models import Party, Receipt

    receipt_rows = []
    for receipt in db.session.scalars(
        db.select(Receipt)
        .join(Party)
        .where(
            Party.applies_kdv.is_(True),
            Receipt.voided_at.is_(None),
            db.extract("year", Receipt.payment_date) == year,
            db.extract("month", Receipt.payment_date) == month,
        )
        .order_by(Receipt.payment_date, Receipt.id)
    ):
        doc = receipt_document(receipt)
        net, vat = receipt_split(receipt.amount)
        receipt_rows.append(
            {
                "receipt": receipt,
                "net": net,
                "vat": vat,
                "doc": doc,
                "stale": bool(doc and not receipt_draft_is_current(doc, receipt)),
                "missing": missing_invoice_fields(receipt.party),
            }
        )
    return render_template(
        "einvoices/index.html",
        receipt_rows=receipt_rows,
        rows=rows,
        documents=documents,
        year=year,
        month=month,
        months=MONTHS,
        mode_label=AUTO_MODES[auto_mode()],
        pending_count=sum(
            1 for row in rows if not row["missing"] and (row["summary"].id not in documents or row["stale"])
        ),
    )


@einvoices_bp.post("/prepare-all")
@login_required
@permissions_required("settings.manage")
def prepare_all():
    year = request.form.get("year", type=year_arg) or date.today().year
    month = request.form.get("month", type=month_arg) or date.today().month
    prepared, skipped = prepare_many(period_summaries(year, month))
    db.session.commit()
    if prepared:
        flash(
            f"{prepared} doktor için fatura taslağı hazırlandı. Resmi fatura değildir; gönderim yapılmadı.", "success"
        )
    else:
        flash("Hazırlanacak yeni veya güncellenecek taslak yok.", "info")
    if skipped:
        flash(
            f"{len(skipped)} doktor atlandı — " + "; ".join(skipped[:5]) + (" …" if len(skipped) > 5 else ""), "warning"
        )
    return redirect(url_for("einvoices.index", year=year, month=month))


@einvoices_bp.post("/<int:makbuz_id>/prepare")
@login_required
@permissions_required("settings.manage")
def prepare(makbuz_id):
    summary = db.get_or_404(Makbuz, makbuz_id)
    try:
        prepare_document(summary)
        db.session.commit()
        flash("Fatura taslağı hazırlandı. Resmi fatura değildir; entegratöre gönderilmedi.", "success")
        return redirect(url_for("einvoices.draft", makbuz_id=summary.id))
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("einvoices.index", year=summary.year, month=summary.month))


@einvoices_bp.get("/<int:makbuz_id>/taslak")
@login_required
@permissions_required("billing.view")
def draft(makbuz_id):
    """Hazırlanmış taslağın fatura görünümünde önizlemesi (kayıtlı JSON'dan, yeniden hesaplamadan)."""
    import json

    summary = db.get_or_404(Makbuz, makbuz_id)
    document = db.session.scalar(db.select(EInvoiceDocument).where(EInvoiceDocument.makbuz_id == summary.id))
    if document is None:
        flash("Bu dönem için henüz fatura taslağı hazırlanmadı.", "warning")
        return redirect(url_for("einvoices.index", year=summary.year, month=summary.month))
    payload = json.loads(document.payload_json)
    return render_template(
        "einvoices/draft.html",
        party=summary.party,
        document=document,
        doc=payload,
        is_current=preparation_is_current(document, summary),
        back_url=url_for("einvoices.index", year=summary.year, month=summary.month),
        delete_url=url_for("einvoices.delete_draft_route", makbuz_id=summary.id),
    )


def _receipt_back(receipt) -> str:
    return url_for("einvoices.index", year=receipt.payment_date.year, month=receipt.payment_date.month)


@einvoices_bp.post("/fis/<int:receipt_id>/hazirla")
@login_required
@permissions_required("settings.manage")
def prepare_receipt(receipt_id):
    """Tahsilat fişindeki ödenen tutar kadar (KDV dahil) fatura taslağı."""
    from app.models.models import Receipt

    receipt = db.get_or_404(Receipt, receipt_id)
    try:
        prepare_receipt_document(receipt)
        db.session.commit()
        flash("Ödenen tutar kadar fatura taslağı hazırlandı. Resmi fatura değildir; gönderim yapılmadı.", "success")
        return redirect(url_for("einvoices.receipt_draft", receipt_id=receipt.id))
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(request.referrer or _receipt_back(receipt))


@einvoices_bp.get("/fis/<int:receipt_id>/taslak")
@login_required
@permissions_required("billing.view")
def receipt_draft(receipt_id):
    import json

    from app.models.models import Receipt

    receipt = db.get_or_404(Receipt, receipt_id)
    document = receipt_document(receipt)
    if document is None:
        flash("Bu tahsilat için henüz fatura taslağı hazırlanmadı.", "warning")
        return redirect(_receipt_back(receipt))
    return render_template(
        "einvoices/draft.html",
        party=receipt.party,
        document=document,
        doc=json.loads(document.payload_json),
        is_current=receipt_draft_is_current(document, receipt),
        back_url=_receipt_back(receipt),
        delete_url=url_for("einvoices.delete_receipt_draft_route", receipt_id=receipt.id),
    )


@einvoices_bp.post("/fis/<int:receipt_id>/taslak/sil")
@login_required
@permissions_required("settings.manage")
def delete_receipt_draft_route(receipt_id):
    from app.models.models import Receipt

    receipt = db.get_or_404(Receipt, receipt_id)
    try:
        number = delete_receipt_draft(receipt)
        db.session.commit()
        flash(f"{number} numaralı fatura taslağı silindi.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(_receipt_back(receipt))


@einvoices_bp.post("/<int:makbuz_id>/taslak/sil")
@login_required
@permissions_required("settings.manage")
def delete_draft_route(makbuz_id):
    summary = db.get_or_404(Makbuz, makbuz_id)
    try:
        number = delete_draft(summary)
        db.session.commit()
        flash(f"{number} numaralı fatura taslağı silindi.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("einvoices.index", year=summary.year, month=summary.month))
