"""Arayüzün kendi JSON uç noktaları (oturum gerektirir).

Uygulama dışarıya API hizmeti sunmaz; buradaki tek uç nokta ⌘K hızlı arama
paletinin kullandığı aramadır.
"""

from flask import Blueprint, jsonify, request

from app.authz import api_permissions_required
from app.extensions import db
from app.models.models import Party, PartyType, WorkOrder
from app.services.search_service import tr_contains, tr_order

api_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")


@api_bp.route("/search")
@api_permissions_required("clinical.view")
def global_search():
    """Cmd+K hızlı arama paleti için doktor, hasta ve iş emri araması."""
    search = request.args.get("q", "").strip()
    if not search:
        return jsonify({"items": []})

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
