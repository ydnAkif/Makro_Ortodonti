"""Salt okunur JSON API katmanı.

Gelecekteki mobil uygulamalar veya dış entegrasyonlar için temel
REST API endpoint'leri. Tümü ``/api/v1/`` önekine bağlıdır.

Endpoints:
    GET /api/v1/parties              — Diş hekimleri listesi
    GET /api/v1/parties/<id>         — Tek hekim detayı + iş emirleri
    GET /api/v1/work-orders          — İş emirleri (dönem filtresi ile)
    GET /api/v1/makbuzlar            — Makbuz listesi (dönem filtresi ile)
    GET /api/v1/makbuzlar/<id>       — Tek makbuz detayı
    GET /api/v1/treatments           — Tedavi kataloğu
    GET /api/v1/exchange-rate        — Güncel döviz kuru
    GET /api/v1/dashboard            — Panel özeti
"""

from datetime import date
from decimal import Decimal

from flask import Blueprint, Response, jsonify, request

from app.authz import api_permissions_required
from app.extensions import db
from app.services.validation_service import month_arg, year_arg
from app.models.models import (
    Makbuz,
    Party,
    PartyType,
    Treatment,
    WorkOrder,
)
from app.services.exchange_service import get_latest_rate
from app.services.search_service import tr_contains, tr_order

api_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")


def _json_safe(obj):
    """JSON güvenli dönüştürme; Decimal değerleri hassasiyet için metin tutar."""
    if obj is None:
        return None
    if isinstance(obj, Decimal):
        return format(obj, "f")
    if isinstance(obj, date):
        return obj.isoformat()
    return obj


def _serialize_party(p: Party) -> dict:
    return {
        "id": p.id,
        "party_type": p.party_type.value if hasattr(p.party_type, "value") else p.party_type,
        "name": p.name,
        "phone": p.phone,
        "email": p.email,
        "address": p.address,
        "tax_id": p.tax_id,
        "is_active": p.is_active,
        "previous_balance": _json_safe(p.previous_balance),
        "previous_balance_outstanding": _json_safe(p.previous_balance_outstanding),
    }


def _serialize_work_order(wo: WorkOrder) -> dict:
    return {
        "id": wo.id,
        "party_id": wo.party_id,
        "work_date": _json_safe(wo.work_date),
        "patient_name": wo.patient_name,
        "apparatus_type": wo.apparatus_type,
        "extra_addons": wo.extra_addons,
        "apparatus_price": _json_safe(wo.apparatus_price),
        "extra_price": _json_safe(wo.extra_price),
        "total_price": _json_safe(wo.total_price),
        "is_remake": getattr(wo, "is_remake", False),
        "notes": wo.notes,
    }


def _serialize_makbuz(m: Makbuz) -> dict:
    return {
        "id": m.id,
        "party_id": m.party_id,
        "party_name": m.party.name if m.party else None,
        "year": m.year,
        "month": m.month,
        "work_order_count": m.work_order_count,
        "subtotal": _json_safe(m.subtotal),
        "vat_applied": m.vat_applied,
        "vat_rate": _json_safe(m.vat_rate),
        "vat_amount": _json_safe(m.vat_amount),
        "grand_total": _json_safe(m.grand_total),
        "status": m.status,
        "outstanding_amount": _json_safe(m.outstanding_amount),
    }


def _serialize_treatment(t: Treatment) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "category": t.category,
        "price_eur": _json_safe(t.price_eur),
        "currency": t.currency,
        "is_active": t.is_active,
    }


# ---------------------------------------------------------------------------
# Parties & Global Search
# ---------------------------------------------------------------------------


@api_bp.route("/parties")
@api_permissions_required("clinical.view")
def list_parties():
    search = request.args.get("q", "").strip()
    q = db.select(Party).where(
        Party.party_type == PartyType.DENTIST,
        Party.is_active.is_(True),
    )
    if search:
        q = q.where(db.or_(tr_contains(Party.name, search), Party.phone.contains(search)))
    q = q.order_by(tr_order(Party.name))
    parties = db.session.execute(q).scalars().all()
    return jsonify([_serialize_party(p) for p in parties])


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


@api_bp.route("/parties/<int:party_id>")
@api_permissions_required("clinical.view")
def get_party(party_id):
    p = db.session.get(Party, party_id)
    if not p:
        return jsonify({"error": "Doktor bulunamadı"}), 404

    year = request.args.get("year", date.today().year, type=year_arg)
    month = request.args.get("month", date.today().month, type=month_arg)

    work_orders = (
        db.session.execute(
            db.select(WorkOrder)
            .where(
                WorkOrder.party_id == party_id,
                db.extract("year", WorkOrder.work_date) == year,
                db.extract("month", WorkOrder.work_date) == month,
            )
            .order_by(WorkOrder.work_date.desc())
        )
        .scalars()
        .all()
    )

    makbuz = db.session.execute(
        db.select(Makbuz).where(Makbuz.party_id == party_id, Makbuz.year == year, Makbuz.month == month)
    ).scalar_one_or_none()

    return jsonify(
        {
            "party": _serialize_party(p),
            "period": {"year": year, "month": month},
            "work_orders": [_serialize_work_order(wo) for wo in work_orders],
            "makbuz": _serialize_makbuz(makbuz) if makbuz else None,
        }
    )


# ---------------------------------------------------------------------------
# Work Orders
# ---------------------------------------------------------------------------


@api_bp.route("/work-orders")
@api_permissions_required("clinical.view")
def list_work_orders():
    year = request.args.get("year", date.today().year, type=year_arg)
    month = request.args.get("month", date.today().month, type=month_arg)

    work_orders = (
        db.session.execute(
            db.select(WorkOrder)
            .join(Party, WorkOrder.party_id == Party.id)
            .where(
                db.extract("year", WorkOrder.work_date) == year,
                db.extract("month", WorkOrder.work_date) == month,
                Party.is_active.is_(True),
            )
            .order_by(WorkOrder.work_date.desc())
        )
        .scalars()
        .all()
    )

    return jsonify(
        {
            "period": {"year": year, "month": month},
            "count": len(work_orders),
            "total": _json_safe(sum((wo.total_price for wo in work_orders), Decimal("0.00"))),
            "work_orders": [_serialize_work_order(wo) for wo in work_orders],
        }
    )


# ---------------------------------------------------------------------------
# Makbuzlar
# ---------------------------------------------------------------------------


@api_bp.route("/makbuzlar")
@api_permissions_required("billing.view")
def list_makbuzlar():
    year = request.args.get("year", date.today().year, type=year_arg)
    month = request.args.get("month", date.today().month, type=month_arg)

    makbuzlar = (
        db.session.execute(
            db.select(Makbuz)
            .join(Party, Makbuz.party_id == Party.id)
            .where(
                Makbuz.year == year,
                Makbuz.month == month,
                Party.is_active.is_(True),
            )
            .order_by(Makbuz.grand_total.desc())
        )
        .scalars()
        .all()
    )

    return jsonify(
        {
            "period": {"year": year, "month": month},
            "count": len(makbuzlar),
            "makbuzlar": [_serialize_makbuz(m) for m in makbuzlar],
        }
    )


@api_bp.route("/makbuzlar/<int:makbuz_id>")
@api_permissions_required("billing.view")
def get_makbuz(makbuz_id):
    m = db.session.get(Makbuz, makbuz_id)
    if not m:
        return jsonify({"error": "Makbuz bulunamadı"}), 404

    work_orders = (
        db.session.execute(
            db.select(WorkOrder)
            .where(
                WorkOrder.party_id == m.party_id,
                db.extract("year", WorkOrder.work_date) == m.year,
                db.extract("month", WorkOrder.work_date) == m.month,
            )
            .order_by(WorkOrder.work_date.desc())
        )
        .scalars()
        .all()
    )

    return jsonify(
        {
            "makbuz": _serialize_makbuz(m),
            "work_orders": [_serialize_work_order(wo) for wo in work_orders],
        }
    )


# ---------------------------------------------------------------------------
# Treatments
# ---------------------------------------------------------------------------


@api_bp.route("/treatments")
@api_permissions_required("clinical.view")
def list_treatments():
    category = request.args.get("category")
    q = db.select(Treatment).where(Treatment.is_active.is_(True))
    if category:
        q = q.where(Treatment.category == category)
    q = q.order_by(tr_order(Treatment.name))
    treatments = db.session.execute(q).scalars().all()
    return jsonify([_serialize_treatment(t) for t in treatments])


# ---------------------------------------------------------------------------
# Exchange Rate
# ---------------------------------------------------------------------------


@api_bp.route("/exchange-rate")
@api_permissions_required("clinical.view")
def get_exchange_rate():
    rate = get_latest_rate()
    if rate is None:
        return jsonify({"error": "Döviz kuru bulunamadı"}), 404
    return jsonify({"eur_to_try": _json_safe(rate)})


# ---------------------------------------------------------------------------
# Dashboard summary
# ---------------------------------------------------------------------------


@api_bp.route("/dashboard")
@api_permissions_required("clinical.view")
def dashboard_summary():
    from datetime import timedelta

    today = date.today()
    month_start = today.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)

    active_dentists = (
        db.session.execute(
            db.select(db.func.count(Party.id)).where(Party.party_type == PartyType.DENTIST, Party.is_active.is_(True))
        ).scalar()
        or 0
    )

    monthly_wo_count = (
        db.session.execute(
            db.select(db.func.count(WorkOrder.id))
            .join(Party, WorkOrder.party_id == Party.id)
            .where(
                WorkOrder.work_date >= month_start,
                WorkOrder.work_date < next_month,
                Party.is_active.is_(True),
            )
        ).scalar()
        or 0
    )

    monthly_work_order_prices = (
        db.session.execute(
            db.select(WorkOrder.total_price)
            .join(Party, WorkOrder.party_id == Party.id)
            .where(
                WorkOrder.work_date >= month_start,
                WorkOrder.work_date < next_month,
                Party.is_active.is_(True),
            )
        )
        .scalars()
        .all()
    )
    monthly_total_try = sum(monthly_work_order_prices, Decimal("0.00"))

    return jsonify(
        {
            "active_dentists": active_dentists,
            "monthly_work_orders": monthly_wo_count,
            "monthly_total_try": _json_safe(monthly_total_try),
            "eur_to_try": _json_safe(get_latest_rate() or Decimal("0")),
        }
    )


# ---------------------------------------------------------------------------
# Background PDF Queue Endpoints
# ---------------------------------------------------------------------------


def _generate_makbuz_pdf_for_job(makbuz_id: int) -> bytes:
    from app.services.makbuz_pdf_service import generate_makbuz_pdf
    from app.services.makbuz_service import get_work_orders_for_period

    makbuz = db.session.get(Makbuz, makbuz_id)
    if not makbuz:
        raise ValueError("Makbuz bulunamadı")
    work_orders = get_work_orders_for_period(makbuz.party_id, makbuz.year, makbuz.month)
    return generate_makbuz_pdf(makbuz, work_orders)


@api_bp.route("/makbuzlar/<int:makbuz_id>/pdf-job", methods=["POST"])
@api_permissions_required("billing.view")
def enqueue_makbuz_pdf(makbuz_id: int):
    """Arka plan PDF kuyruğuna (PdfQueue) makbuz PDF üretim işi gönder."""
    from app.services.pdf_queue import PdfQueue

    m = db.session.get(Makbuz, makbuz_id)
    if not m:
        return jsonify({"error": "Makbuz bulunamadı"}), 404

    job_id = PdfQueue.submit(_generate_makbuz_pdf_for_job, makbuz_id)
    return jsonify({"job_id": job_id, "status": "pending"}), 202


@api_bp.route("/pdf-jobs/<string:job_id>")
@api_permissions_required("billing.view")
def get_pdf_job_status(job_id: str):
    """Arka plan PDF işinin durumunu sorgula veya tamamlandıysa (?download=1) indir."""
    from app.services.pdf_queue import PdfQueue

    job = PdfQueue.get_result(job_id)
    if job is None:
        return jsonify({"error": "PDF işi bulunamadı"}), 404

    if request.args.get("download") == "1" and job.status == "completed" and job.result:
        return Response(
            job.result,
            mimetype="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="pdf-{job_id}.pdf"'},
        )

    return jsonify(
        {
            "job_id": job.job_id,
            "status": job.status,
            "error": job.error,
            "ready": job.status == "completed" and job.result is not None,
        }
    )
