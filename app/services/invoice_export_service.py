"""Sağlayıcıdan bağımsız aylık fatura listesi. Resmi fatura düzenlemez."""

import io
from datetime import date
from decimal import Decimal

from app.constants import MONTHS, VAT_RATE
from app.extensions import db
from app.models.models import Party, PartyType
from app.services.makbuz_service import generate_makbuz


def export_invoice_list_xlsx(year: int, month: int) -> io.BytesIO:
    """Faturalı (`applies_kdv=True`) doktorların o ayki fatura verilerini, herhangi bir fatura programına aktarılabilecek Excel olarak üretir."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    doctors = (
        db.session.execute(
            db.select(Party)
            .where(
                Party.party_type == PartyType.DENTIST,
                Party.is_active.is_(True),
                Party.applies_kdv.is_(True),
            )
            .order_by(Party.name)
        )
        .scalars()
        .all()
    )

    wb = Workbook()
    ws = wb.active
    ws.title = f"Fatura_{year}_{month:02d}"

    headers = [
        "Belge No",
        "Fatura Tarihi",
        "Müşteri Resmi Ünvanı",
        "VKN / TCKN",
        "Vergi Dairesi",
        "Fatura Türü",
        "Hizmet / Açıklama",
        "İş Emri Adedi",
        "Matrah (TL)",
        "KDV Oranı (%)",
        "KDV Tutarı (TL)",
        "Genel Toplam (TL)",
        "E-Posta",
        "Telefon",
        "Adres",
        "Fatura Durumu",
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    month_name = MONTHS[month - 1][1]
    today_str = date.today().strftime("%d.%m.%Y")

    for doc in doctors:
        makbuz = generate_makbuz(
            doc.id,
            year,
            month,
            vat_applied=True,
            vat_rate=VAT_RATE,
        )
        if makbuz.grand_total <= Decimal("0.00"):
            continue
        tax_id = (doc.tax_id or "").strip()
        fatura_turu = "Mükellef sorgusu bekliyor"
        ws.append(
            [
                makbuz.einvoice_invoice_no or "",
                today_str,
                doc.billing_title or doc.display_name,
                tax_id,
                doc.tax_office or "",
                fatura_turu,
                f"{month_name} {year} Ortodontik Laboratuvar Hizmet Bedeli",
                makbuz.work_order_count,
                float(makbuz.subtotal),
                float(makbuz.vat_rate),
                float(makbuz.vat_amount),
                float(makbuz.grand_total),
                doc.email or "",
                doc.phone or "",
                doc.address or "",
                "Kesildi" if makbuz.einvoice_status == "sent" else "Bekliyor",
            ]
        )

    note = wb.create_sheet("Bilgilendirme")
    note.append(["Bu liste resmi fatura değildir. Mükellefiyet sorgulanmadan belge türü belirlenmez."])
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out
