"""Domain service for makbuz resolution, generation and list filtering."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from sqlalchemy import extract

from app.constants import MONTHS, VAT_RATE
from app.extensions import db
from app.models.models import WorkOrder, Party, Makbuz, money
from app.services.validation_service import month_arg, parse_date, year_arg
from app.services.formatting import format_tl

STATUS_LABELS = {
    Makbuz.STATUS_DRAFT: "Açık Bakiye",
    Makbuz.STATUS_SENT: "Tahsilat Bekliyor",
    Makbuz.STATUS_PAID: "Ödendi",
}


def get_work_orders_for_period(party_id: int, year: int, month: int) -> list[WorkOrder]:
    """Return work orders for a given party and (year, month) ordered by work_date desc."""
    return list(
        db.session.execute(
            db.select(WorkOrder)
            .where(
                WorkOrder.party_id == party_id,
                extract("year", WorkOrder.work_date) == year,
                extract("month", WorkOrder.work_date) == month,
            )
            .order_by(WorkOrder.work_date.desc())
        )
        .scalars()
        .all()
    )


def generate_makbuz(party_id: int, year: int, month: int, vat_applied: bool, vat_rate: Decimal) -> Makbuz:
    """Belirtilen döneme ait iş emirlerini aylık hesap özetine dönüştür / günceller.

    Gönderilmiş özetler resmi belge olmadığı için güncellenebilir. Tahsilat
    hareketi varsa hareket korunur; yeni toplam üzerinden kalan bakiye ve
    ödeme durumu yeniden hesaplanır.

    NOT: Fonksiyon db.session.flush() yapar ama commit() ağaç sahibi koda bırakılır.
    """
    existing = db.session.execute(
        db.select(Makbuz).where(Makbuz.party_id == party_id, Makbuz.year == year, Makbuz.month == month)
    ).scalar_one_or_none()

    work_orders = (
        db.session.execute(
            db.select(WorkOrder)
            .where(
                WorkOrder.party_id == party_id,
                extract("year", WorkOrder.work_date) == year,
                extract("month", WorkOrder.work_date) == month,
            )
            .order_by(WorkOrder.work_date.desc())
        )
        .scalars()
        .all()
    )

    subtotal = money(sum((wo.total_price for wo in work_orders), Decimal("0.00")))
    if existing and (existing.payment_entries or existing.collected_amount > 0):
        # Tahsilatlı dönemin kayıtlı KDV tercihi geçerlidir; doktorun sonradan değişen ayarı uygulanmaz.
        vat_applied = bool(existing.vat_applied)
        vat_rate = existing.vat_rate if existing.vat_rate is not None else vat_rate
    rate = (
        (existing.vat_rate if existing and existing.vat_applied == vat_applied else vat_rate)
        if vat_applied
        else Decimal("0.00")
    )

    if existing and (existing.payment_entries or existing.collected_amount > 0):
        raw_collected = (
            money(sum((entry.amount for entry in existing.payment_entries), Decimal("0.00")))
            if existing.payment_entries
            else money(existing.paid_amount)
        )
        new_total = money(subtotal + money(subtotal * rate / Decimal("100")))
        if new_total < raw_collected:
            raise ValueError(
                f"{year}-{month:02d} dönemine {format_tl(raw_collected)} tahsilat kaydedilmiş; dönem toplamı "
                f"{format_tl(new_total)} tutarına düşürülemez. Önce ilgili tahsilat fişini geri alın."
            )

    makbuz = existing or Makbuz(party_id=party_id, year=year, month=month)
    makbuz.work_order_count = len(work_orders)
    makbuz.subtotal = subtotal
    makbuz.vat_applied = vat_applied
    makbuz.vat_rate = rate
    has_collection = bool(existing and existing.collected_amount > 0)
    if not has_collection and not makbuz.sent_at:
        makbuz.status = Makbuz.STATUS_DRAFT
    makbuz.generated_at = datetime.now().astimezone()
    makbuz.recalculate_totals()

    if has_collection:
        makbuz.status = (
            Makbuz.STATUS_PAID
            if makbuz.collected_amount >= makbuz.grand_total and makbuz.grand_total > 0
            else Makbuz.STATUS_SENT
            if makbuz.sent_at
            else Makbuz.STATUS_DRAFT
        )

    if not existing:
        db.session.add(makbuz)
    db.session.flush()
    from app.services.einvoice_service import invalidate_preparation

    invalidate_preparation(makbuz)
    return makbuz


def resolve_makbuzlar_query(request_args: dict) -> dict:
    """Helper to parse makbuzlar list filters and return period data & aggregated doctor status."""
    today = date.today()
    view = request_args.get("view", "month")
    if view not in ("day", "month", "year", "all"):
        view = "month"

    try:
        year = year_arg(request_args.get("year", today.year))
    except (ValueError, TypeError):
        year = today.year

    try:
        month = month_arg(request_args.get("month", today.month))
    except (ValueError, TypeError):
        month = today.month

    date_str = str(request_args.get("date", "")).strip()
    selected_date = parse_date(date_str) or today

    previous_date = (selected_date - timedelta(days=1)).isoformat()
    next_date = (selected_date + timedelta(days=1)).isoformat()

    prev_nav_month = 12 if month == 1 else month - 1
    prev_nav_year = year - 1 if month == 1 else year
    next_nav_month = 1 if month == 12 else month + 1
    next_nav_year = year + 1 if month == 12 else year

    wo_query = db.select(WorkOrder).join(Party, WorkOrder.party_id == Party.id).where(Party.is_active.is_(True))
    makbuz_query = db.select(Makbuz).join(Party, Makbuz.party_id == Party.id).where(Party.is_active.is_(True))

    if view == "all":
        period_label = "Tüm Zamanlar"
    elif view == "year":
        wo_query = wo_query.where(extract("year", WorkOrder.work_date) == year)
        makbuz_query = makbuz_query.where(Makbuz.year == year)
        period_label = f"{year} Yılı"
    elif view == "day":
        wo_query = wo_query.where(WorkOrder.work_date == selected_date)
        makbuz_query = makbuz_query.where(Makbuz.year == selected_date.year, Makbuz.month == selected_date.month)
        period_label = selected_date.strftime("%d.%m.%Y")
    else:  # view == "month"
        wo_query = wo_query.where(
            extract("year", WorkOrder.work_date) == year,
            extract("month", WorkOrder.work_date) == month,
        )
        makbuz_query = makbuz_query.where(Makbuz.year == year, Makbuz.month == month)
        period_label = f"{MONTHS[month - 1][1]} {year}"

    work_orders = db.session.execute(wo_query).scalars().all()
    all_makbuzlar = db.session.execute(makbuz_query).scalars().all()

    makbuz_by_party = {m.party_id: m for m in all_makbuzlar}

    doctor_data = {}
    for wo in work_orders:
        pid = wo.party_id
        if pid not in doctor_data:
            doctor_data[pid] = {
                "party": wo.party,
                "party_id": pid,
                "count": 0,
                "total_apparatus": Decimal("0.00"),
                "total_extra": Decimal("0.00"),
                "total_price": Decimal("0.00"),
                "makbuz": makbuz_by_party.get(pid),
            }
        d = doctor_data[pid]
        d["count"] += 1
        d["total_apparatus"] += wo.apparatus_price
        d["total_extra"] += wo.extra_price
        d["total_price"] += wo.total_price

    for pid, makbuz in makbuz_by_party.items():
        # Günlük görünüm yalnızca o gün işi olan doktorları listeler; özet
        # kaydı ayın tamamını kapsadığı için burada eklenmez.
        if view == "day":
            continue
        if pid not in doctor_data and makbuz.party and makbuz.party.is_active:
            doctor_data[pid] = {
                "party": makbuz.party,
                "party_id": pid,
                "count": makbuz.work_order_count or 0,
                "total_apparatus": Decimal("0.00"),
                "total_extra": Decimal("0.00"),
                "total_price": makbuz.subtotal or Decimal("0.00"),
                "makbuz": makbuz,
            }

    doctors = sorted(doctor_data.values(), key=lambda x: x["total_price"], reverse=True)

    # Only fetch makbuzlar for doctors that actually appear in this view
    party_ids_in_view = [d["party_id"] for d in doctors]
    makbuzlar_by_party_all: dict[int, list[Makbuz]] = {}
    if party_ids_in_view:
        all_party_makbuzlar = (
            db.session.execute(
                db.select(Makbuz).where(Makbuz.party_id.in_(party_ids_in_view)).order_by(Makbuz.year, Makbuz.month)
            )
            .scalars()
            .all()
        )
        for m in all_party_makbuzlar:
            makbuzlar_by_party_all.setdefault(m.party_id, []).append(m)

    for d in doctors:
        pid = d["party_id"]
        party = d["party"]

        # 1. Dönem işleri ve KDV
        party_m_list = makbuzlar_by_party_all.get(pid, [])
        d["subtotal"] = money(d["total_price"])
        period_makbuz = d.get("makbuz")
        makbuz_kdv = period_makbuz.vat_applied if period_makbuz else party.applies_kdv
        if view in ("year", "all"):
            # Yıllık/tüm dönem KDV'si dönem özetlerinin toplamıdır; toplam
            # matrah üzerinden yeniden hesaplamak yuvarlama farkı üretir.
            period_scope = [m for m in party_m_list if view == "all" or m.year == year]
            d["vat_amount"] = money(sum((m.vat_amount for m in period_scope), Decimal("0.00")))
        elif makbuz_kdv:
            d["vat_amount"] = money(d["subtotal"] * VAT_RATE / Decimal("100"))
        else:
            d["vat_amount"] = Decimal("0.00")
        d["grand_total"] = money(d["subtotal"] + d["vat_amount"])

        # 2. Seçili dönemin tahsilatı
        if view == "month":
            period_makbuzlar = [m for m in party_m_list if m.year == year and m.month == month]
            prior_makbuzlar = [m for m in party_m_list if (m.year * 100 + m.month) < (year * 100 + month)]
        elif view == "year":
            period_makbuzlar = [m for m in party_m_list if m.year == year]
            prior_makbuzlar = [m for m in party_m_list if m.year < year]
        elif view == "day":
            period_makbuzlar = [
                m for m in party_m_list if m.year == selected_date.year and m.month == selected_date.month
            ]
            prior_makbuzlar = [
                m for m in party_m_list if (m.year * 100 + m.month) < (selected_date.year * 100 + selected_date.month)
            ]
        else:  # view == "all"
            period_makbuzlar = party_m_list
            prior_makbuzlar = []

        d["collected_amount"] = money(sum((m.collected_amount for m in period_makbuzlar), Decimal("0.00")))

        # 3. Devreden (önceki açık dönemler + açılış borcu)
        prior_unpaid = money(sum((m.outstanding_amount for m in prior_makbuzlar), Decimal("0.00")))
        d["carried_over_balance"] = money(prior_unpaid + party.previous_balance_outstanding)

        # 4. Toplam borç. Günlük görünümde gösterilen tutar yalnızca o günün
        # işidir, ama tahsilat ay geneline kaydedilir; bakiye bu yüzden ayın
        # özet toplamı üzerinden hesaplanır.
        if view == "day" and period_makbuzlar:
            balance_base = money(sum((m.grand_total for m in period_makbuzlar), Decimal("0.00")))
        else:
            balance_base = d["grand_total"]
        current_outstanding = money(max(balance_base - d["collected_amount"], Decimal("0.00")))
        d["total_due"] = money(current_outstanding + d["carried_over_balance"])

        # 5. Kalan net/KDV: KDV payı yalnızca bu dönemin açık tutarından
        # ayrılır; devreden borca KDV eklenmez (CLAUDE.md KDV kuralı).
        if makbuz_kdv and current_outstanding > 0 and view in ("day", "month"):
            current_net = money(current_outstanding / (Decimal("1.00") + (VAT_RATE / Decimal("100"))))
            d["kalan_kdv"] = money(current_outstanding - current_net)
        else:
            d["kalan_kdv"] = Decimal("0.00")
        d["kalan_net"] = money(d["total_due"] - d["kalan_kdv"])

        # Set reference makbuz for detail route if available
        if period_makbuzlar:
            d["makbuz"] = period_makbuzlar[-1]
        elif party_m_list:
            d["makbuz"] = party_m_list[-1]
        else:
            d["makbuz"] = None

        if view == "month":
            d["work_orders_url"] = f"/parties/{d['party_id']}?year={year}&month={month}"
        elif view == "year":
            d["work_orders_url"] = f"/parties/{d['party_id']}?year={year}"
        elif view == "day":
            d["work_orders_url"] = f"/parties/{d['party_id']}?date={selected_date.isoformat()}"
        else:
            d["work_orders_url"] = f"/parties/{d['party_id']}"

    status_counts = {
        "all": len(doctors),
        "draft": sum(1 for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_DRAFT),
        "sent": sum(1 for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_SENT),
        "paid": sum(1 for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_PAID),
    }
    status_filter = str(request_args.get("status_filter", "all"))
    if status_filter == "draft":
        doctors = [d for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_DRAFT]
    elif status_filter == "sent":
        doctors = [d for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_SENT]
    elif status_filter == "paid":
        doctors = [d for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_PAID]
    elif status_filter == "unprepared":
        doctors = [d for d in doctors if d["makbuz"] is None]

    sort = str(request_args.get("sirala", "doktor"))
    key = sort.lstrip("-")
    from app.services.search_service import tr_collation_key

    numeric_keys = {
        "is": "count",
        "tutar": "grand_total",
        "devreden": "carried_over_balance",
        "odenen": "collected_amount",
        "bakiye": "total_due",
    }
    if key in numeric_keys:
        doctors.sort(key=lambda row: (row[numeric_keys[key]], row["party_id"]), reverse=sort.startswith("-"))
    else:
        doctors.sort(key=lambda row: tr_collation_key(row["party"].display_name), reverse=sort.startswith("-"))

    grand_total_apparatus = sum((d["total_apparatus"] for d in doctors), Decimal("0.00"))
    grand_total_extra = sum((d["total_extra"] for d in doctors), Decimal("0.00"))
    grand_total_price = sum((d["grand_total"] for d in doctors), Decimal("0.00"))
    grand_total_count = sum(d["count"] for d in doctors)
    preparation_count = sum(1 for d in doctors if d["makbuz"] is None or d["makbuz"].status == Makbuz.STATUS_DRAFT)
    draft_count = sum(1 for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_DRAFT)
    awaiting_payment_count = sum(1 for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_SENT)
    paid_count = sum(1 for d in doctors if d["makbuz"] and d["makbuz"].status == Makbuz.STATUS_PAID)
    deletable_count = sum(
        1 for d in doctors if d["makbuz"] and not d["makbuz"].payment_entries and d["makbuz"].collected_amount <= 0
    )

    try:
        page = max(int(request_args.get("page", 1)), 1)
    except (ValueError, TypeError):
        page = 1
    try:
        per_page = max(min(int(request_args.get("per_page", 50)), 200), 10)
    except (ValueError, TypeError):
        per_page = 50

    total_doctors = len(doctors)
    total_pages = max((total_doctors + per_page - 1) // per_page, 1)
    if page > total_pages:
        page = total_pages
    paginated_doctors = doctors[(page - 1) * per_page : page * per_page]

    return {
        "doctors": paginated_doctors,
        "all_doctors": doctors,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "total_doctors": total_doctors,
        "view": view,
        "selected_date": selected_date,
        "year": year,
        "month": month,
        "months": MONTHS,
        "years": list(range(today.year - 3, today.year + 2)),
        "period_label": period_label,
        "status_filter": status_filter,
        "status_labels": STATUS_LABELS,
        "status_counts": status_counts,
        "preparation_count": preparation_count,
        "draft_count": draft_count,
        "awaiting_payment_count": awaiting_payment_count,
        "paid_count": paid_count,
        "deletable_count": deletable_count,
        "grand_total_apparatus": grand_total_apparatus,
        "grand_total_extra": grand_total_extra,
        "grand_total_price": grand_total_price,
        "grand_total_count": grand_total_count,
        "today": today,
        "previous_date": previous_date,
        "next_date": next_date,
        "previous_month": prev_nav_month,
        "previous_year": prev_nav_year,
        "next_month": next_nav_month,
        "next_year": next_nav_year,
    }
