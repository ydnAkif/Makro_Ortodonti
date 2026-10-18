"""Arayüzün kendi JSON uç noktaları (oturum gerektirir).

Uygulama dışarıya API hizmeti sunmaz; buradaki tek uç nokta ⌘K hızlı arama
paletinin kullandığı aramadır.
"""

from flask import Blueprint, jsonify, request

from app.authz import api_permissions_required
from app.extensions import db
from app.models.models import Party, PartyType, WorkOrder
from app.services.search_service import tr_contains, tr_fold, tr_order

api_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")

COMMAND_PREFIXES = (
    ("tahsilat", "collect"),
    ("odeme", "collect"),
    ("is emri", "work_order"),
    ("yeni is", "work_order"),
    ("ekstre", "ledger"),
    ("cari", "ledger"),
)
ACTIONS = {
    "collect": ("Tahsilat al", "/payments/collect?party_id={id}"),
    "work_order": ("İş emri ekle", "/parties/work-orders/new?party_id={id}"),
    "ledger": ("Cari ekstre", "/parties/{id}/ledger"),
}


@api_bp.route("/search")
@api_permissions_required("clinical.view")
def global_search():
    """Cmd+K hızlı arama paleti için doktor, hasta ve iş emri araması."""
    search = request.args.get("q", "").strip()
    if not search:
        return jsonify({"items": []})

    # Komut önekleri: "tahsilat ayşe", "iş emri ayşe", "ekstre ayşe".
    folded = tr_fold(search)
    command = None
    for prefix, name in COMMAND_PREFIXES:
        if folded == prefix or folded.startswith(prefix + " "):
            command = name
            search = search[len(prefix) :].strip()
            break

    parties = (
        db.session.execute(
            db.select(Party)
            .where(
                Party.party_type == PartyType.DENTIST,
                Party.is_active.is_(True),
                db.or_(tr_contains(Party.name, search), Party.phone.contains(search)),
            )
            .order_by(tr_order(Party.name))
            .limit(6)
        )
        .scalars()
        .all()
    )

    if command and not search:
        return jsonify({"items": []})

    work_orders = (
        db.session.execute(
            db.select(WorkOrder)
            .join(Party, WorkOrder.party_id == Party.id)
            .where(
                db.or_(
                    tr_contains(WorkOrder.patient_name, search),
                    tr_contains(WorkOrder.apparatus_type, search),
                )
            )
            .order_by(WorkOrder.work_date.desc())
            .limit(6)
        )
        .scalars()
        .all()
    )

    items = []
    # Eşleşen ilk doktorlar için doğrudan eylemler (komut yazıldıysa yalnız o eylem).
    for party in parties[: 3 if command else 1]:
        for key in [command] if command else ["collect", "work_order", "ledger"]:
            label, url = ACTIONS[key]
            items.append(
                {
                    "id": party.id,
                    "type": "Eylem",
                    "name": f"{label} — {party.display_name}",
                    "subtitle": "",
                    "url": url.format(id=party.id),
                }
            )
    if command:
        return jsonify({"items": items})
    for p in parties:
        items.append(
            {
                "id": p.id,
                "type": "Doktor",
                "name": p.display_name,
                "subtitle": p.phone or "",
                "url": f"/parties/{p.id}",
            }
        )
    for wo in work_orders:
        doc_name = wo.party.display_name if wo.party else ""
        items.append(
            {
                "id": wo.id,
                "type": "İş Emri",
                "name": f"{wo.patient_name or 'İsimsiz Hasta'} — {doc_name}",
                "subtitle": wo.work_date.strftime("%d.%m.%Y"),
                "url": f"/parties/{wo.party_id}/work-orders/{wo.id}/edit",
            }
        )
    return jsonify({"items": items})
