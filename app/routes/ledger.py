import logging

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required
from datetime import date

from app.extensions import db
from app.models.models import Party
from app.authz import permissions_required
from app.services.validation_service import parse_date

logger = logging.getLogger(__name__)
ledger_bp = Blueprint("ledger", __name__)


def _ledger_from_request(party: Party):
    from app.services.ledger_service import build_ledger, resolve_range

    start, end, preset = resolve_range(
        request.values.get("preset"),
        parse_date(request.values.get("start", "")),
        parse_date(request.values.get("end", "")),
        date.today(),
    )
    return build_ledger(party, start, end), preset


@ledger_bp.route("/<int:party_id>/ledger")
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


@ledger_bp.route("/<int:party_id>/ledger.pdf")
@login_required
@permissions_required("billing.view")
def party_ledger_pdf(party_id):
    from app.services.document_pdf_service import generate_ledger_pdf
    from app.services.http_utils import pdf_response

    party = db.get_or_404(Party, party_id)
    ledger, _preset = _ledger_from_request(party)
    filename = f"cari_ekstre_{party.name}_{ledger.start:%Y%m%d}_{ledger.end:%Y%m%d}.pdf"
    return pdf_response(generate_ledger_pdf(ledger), filename, download=bool(request.args.get("download")))


@ledger_bp.route("/<int:party_id>/ledger/send", methods=["POST"])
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
        "ledger.party_ledger",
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
