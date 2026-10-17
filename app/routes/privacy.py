from __future__ import annotations

import json
from datetime import datetime, timezone

from flask import Blueprint, Response, abort, render_template, request
from flask_login import login_required

from app.authz import permissions_required
from app.extensions import db
from app.models.models import AuditLog, Makbuz, Party, PartyPayment, WorkOrder


privacy_bp = Blueprint("privacy", __name__)


@privacy_bp.get("/audit")
@login_required
@permissions_required("privacy.audit")
def audit_index():
    page = max(request.args.get("page", 1, type=int), 1)
    action_filter = request.args.get("action", "").strip()
    entity_filter = request.args.get("entity_type", "").strip()
    actor_filter = request.args.get("actor", "").strip()

    stmt = db.select(AuditLog)
    if action_filter:
        stmt = stmt.where(AuditLog.action == action_filter)
    if entity_filter:
        stmt = stmt.where(AuditLog.entity_type == entity_filter)
    if actor_filter:
        stmt = stmt.where(AuditLog.actor_username.ilike(f"%{actor_filter}%"))

    pagination = db.paginate(
        stmt.order_by(AuditLog.occurred_at.desc()),
        page=page,
        per_page=50,
        max_per_page=100,
        error_out=False,
    )
    entity_types = (
        db.session.execute(db.select(AuditLog.entity_type).distinct().order_by(AuditLog.entity_type)).scalars().all()
    )
    return render_template(
        "privacy/audit.html",
        pagination=pagination,
        audit_rows=pagination.items,
        action_filter=action_filter,
        entity_filter=entity_filter,
        actor_filter=actor_filter,
        entity_types=entity_types,
    )


@privacy_bp.get("/parties/<int:party_id>/export")
@login_required
@permissions_required("privacy.export")
def export_party(party_id: int):
    party = db.get_or_404(Party, party_id)
    work_orders = (
        db.session.execute(db.select(WorkOrder).where(WorkOrder.party_id == party.id).order_by(WorkOrder.work_date))
        .scalars()
        .all()
    )
    makbuzlar = (
        db.session.execute(db.select(Makbuz).where(Makbuz.party_id == party.id).order_by(Makbuz.year, Makbuz.month))
        .scalars()
        .all()
    )
    party_payments = (
        db.session.execute(
            db.select(PartyPayment).where(PartyPayment.party_id == party.id).order_by(PartyPayment.payment_date)
        )
        .scalars()
        .all()
    )
    payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "party": {column.name: getattr(party, column.name) for column in Party.__table__.columns},
        "work_orders": [
            {
                "id": wo.id,
                "work_date": wo.work_date,
                "patient_name": wo.patient_name,
                "apparatus_type": wo.apparatus_type,
                "extra_addons": wo.extra_addons,
                "apparatus_price": wo.apparatus_price,
                "extra_price": wo.extra_price,
                "total_price": wo.total_price,
                "is_remake": getattr(wo, "is_remake", False),
                "notes": wo.notes,
            }
            for wo in work_orders
        ],
        "makbuzlar": [
            {
                "id": m.id,
                "year": m.year,
                "month": m.month,
                "status": m.status,
                "work_order_count": m.work_order_count,
                "subtotal": m.subtotal,
                "vat_applied": m.vat_applied,
                "vat_rate": m.vat_rate,
                "vat_amount": m.vat_amount,
                "grand_total": m.grand_total,
                "collected_amount": m.collected_amount,
                "outstanding_amount": m.outstanding_amount,
            }
            for m in makbuzlar
        ],
        "party_payments": [
            {
                "id": pp.id,
                "payment_date": pp.payment_date,
                "amount": pp.amount,
                "method": pp.method,
                "reference": pp.reference,
                "notes": pp.notes,
            }
            for pp in party_payments
        ],
    }
    body = json.dumps(payload, default=str, ensure_ascii=False, indent=2)
    return Response(
        body,
        mimetype="application/json",
        headers={"Content-Disposition": f'attachment; filename="party-{party.id}-kvkk-export.json"'},
    )


@privacy_bp.post("/parties/<int:party_id>/anonymize")
@login_required
@permissions_required("privacy.anonymize")
def anonymize_party(party_id: int):
    party = db.get_or_404(Party, party_id)
    unpaid = (
        db.session.execute(db.select(Makbuz).where(Makbuz.party_id == party.id, Makbuz.status != "paid"))
        .scalars()
        .first()
    )
    if unpaid or party.previous_balance_outstanding > 0:
        abort(409, "Finansal kayıtları bulunan kişi doğrudan anonimleştirilemez; saklama süresini doğrulayın.")
    token = f"ANON-{party.id}"
    party.name = token
    party.phone = None
    party.email = None
    party.address = None
    party.tax_id = None
    party.notes = None
    for optional_attr in ("first_name", "last_name", "date_of_birth", "contact_person", "contact_phone"):
        if hasattr(party, optional_attr):
            setattr(party, optional_attr, None)
    party.is_active = False
    db.session.commit()
    return {"ok": True, "party_id": party.id}
