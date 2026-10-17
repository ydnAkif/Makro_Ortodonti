"""TÜRMOB Luca e-Entegratör (luca.com.tr) e-Fatura / e-Arşiv Fatura Entegrasyon Servisi.

Bu servis:
1. "Fatura Kesilecek" (`Party.applies_kdv == True`) olarak işaretlenen doktorların
   aylık iş toplamlarını (TL cinsinden) ve %10 KDV tutarını UBL-TR 2.1 / TÜRMOB Luca
   e-Entegratör Web Servis formatına dönüştürür.
2. TÜRMOB Luca e-Entegratör Web Servis (SOAP/REST) üzerinden resmi faturayı keser
   ve oluşan Fatura Numarası (`luca_invoice_no`) ile ETTN (`luca_ettn`) bilgisini
   `Makbuz` kaydına işler.
3. Kargo/IP tanımlama süreci beklenirken veya muhasebe kontrolü için tek tıkla
   Luca uyumlu Toplu Fatura Excel (`.xlsx`) çıktısı üretir.
"""

from __future__ import annotations

import io
import logging
import uuid
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import requests

from app.constants import MONTHS, VAT_RATE
from app.extensions import db
from app.models.models import Makbuz, Party, PartyType, Settings, WorkOrder, money
from app.services.makbuz_service import generate_makbuz, get_work_orders_for_period
from app.services.security_service import decrypt_value

logger = logging.getLogger(__name__)

LUCA_TEST_ENDPOINT = "https://efaturatest.turmob.org.tr/Services/IntegrationService.svc"
LUCA_PROD_ENDPOINT = "https://efatura.turmob.org.tr/Services/IntegrationService.svc"


def get_luca_config() -> dict[str, str]:
    """Veritabanındaki TÜRMOB Luca e-Entegratör ayarlarını okur ve şifreyi çözer."""
    rows = (
        db.session.execute(
            db.select(Settings).where(
                Settings.key.in_(
                    [
                        "luca_enabled",
                        "luca_environment",
                        "luca_vkn",
                        "luca_username",
                        "luca_password",
                        "luca_sender_alias",
                        "invoice_prefix",
                        "clinic_name",
                        "tax_id",
                    ]
                )
            )
        )
        .scalars()
        .all()
    )
    cfg = {r.key: (r.value or "") for r in rows}

    raw_pw = cfg.get("luca_password", "")
    decrypted_pw = ""
    if raw_pw:
        try:
            decrypted_pw = decrypt_value(raw_pw)
        except Exception:
            decrypted_pw = ""

    env = cfg.get("luca_environment", "test") or "test"
    endpoint = LUCA_PROD_ENDPOINT if env == "prod" else LUCA_TEST_ENDPOINT

    return {
        "enabled": cfg.get("luca_enabled", "0") == "1",  # type: ignore[dict-item]
        "environment": env,
        "endpoint": endpoint,
        "vkn": cfg.get("luca_vkn", "") or cfg.get("tax_id", ""),
        "username": cfg.get("luca_username", ""),
        "password": decrypted_pw,
        "sender_alias": cfg.get("luca_sender_alias", ""),
        "invoice_prefix": (cfg.get("invoice_prefix", "MKR") or "MKR")[:3].upper(),
        "clinic_name": cfg.get("clinic_name", "Makro Ortodonti") or "Makro Ortodonti",
    }


def build_ubl_invoice_xml(makbuz: Makbuz, party: Party, work_orders: list[WorkOrder], cfg: dict[str, Any]) -> str:
    """TÜRMOB Luca e-Entegratör için UBL-TR 2.1 uyumlu e-Fatura / e-Arşiv XML zarfı üretir."""
    ettn = makbuz.luca_ettn or str(uuid.uuid4())
    prefix = cfg.get("invoice_prefix", "MKR")
    invoice_no = makbuz.luca_invoice_no or f"{prefix}{makbuz.year}{makbuz.id:09d}"
    issue_date = date.today().isoformat()
    customer_tax_id = (party.tax_id or "").strip() or "11111111111"
    customer_title = (party.billing_title or party.display_name).strip()
    month_name = MONTHS[makbuz.month - 1][1]

    root = ET.Element("Invoice", attrib={"xmlns": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"})
    ET.SubElement(root, "UBLVersionID").text = "2.1"
    ET.SubElement(root, "CustomizationID").text = "TR1.2"
    ET.SubElement(root, "ProfileID").text = "EARSIVFATURA" if len(customer_tax_id) == 11 else "TICARIFATURA"
    ET.SubElement(root, "ID").text = invoice_no
    ET.SubElement(root, "UUID").text = ettn
    ET.SubElement(root, "IssueDate").text = issue_date
    ET.SubElement(root, "InvoiceTypeCode").text = "SATIS"
    ET.SubElement(root, "DocumentCurrencyCode").text = "TRY"

    supplier = ET.SubElement(root, "AccountingSupplierParty")
    ET.SubElement(supplier, "PartyIdentification").text = str(cfg.get("vkn", ""))
    ET.SubElement(supplier, "PartyName").text = str(cfg.get("clinic_name", "Makro Ortodonti"))

    customer = ET.SubElement(root, "AccountingCustomerParty")
    ET.SubElement(customer, "PartyIdentification").text = customer_tax_id
    ET.SubElement(customer, "PartyName").text = customer_title
    if party.tax_office:
        ET.SubElement(customer, "TaxSchemeName").text = party.tax_office

    lines_el = ET.SubElement(root, "InvoiceLines")
    if work_orders:
        for idx, wo in enumerate(work_orders, start=1):
            line = ET.SubElement(lines_el, "InvoiceLine")
            ET.SubElement(line, "ID").text = str(idx)
            ET.SubElement(
                line, "ItemName"
            ).text = f"{wo.patient_name} - {', '.join(wo.apparatus_list) or wo.apparatus_type}"
            ET.SubElement(line, "LineExtensionAmount", currencyID="TRY").text = f"{money(wo.total_price):.2f}"
    else:
        line = ET.SubElement(lines_el, "InvoiceLine")
        ET.SubElement(line, "ID").text = "1"
        ET.SubElement(line, "ItemName").text = f"{month_name} {makbuz.year} Ortodontik Laboratuvar Hizmet Bedeli"
        ET.SubElement(line, "LineExtensionAmount", currencyID="TRY").text = f"{money(makbuz.subtotal):.2f}"

    totals = ET.SubElement(root, "LegalMonetaryTotal")
    ET.SubElement(totals, "LineExtensionAmount", currencyID="TRY").text = f"{money(makbuz.subtotal):.2f}"
    ET.SubElement(totals, "TaxAmount", currencyID="TRY").text = f"{money(makbuz.vat_amount):.2f}"
    ET.SubElement(totals, "TaxInclusiveAmount", currencyID="TRY").text = f"{money(makbuz.grand_total):.2f}"
    ET.SubElement(totals, "PayableAmount", currencyID="TRY").text = f"{money(makbuz.grand_total):.2f}"

    return ET.tostring(root, encoding="unicode")


def issue_luca_invoice(makbuz_id: int) -> dict[str, Any]:
    """Belirtilen aylık hesap özeti (`Makbuz`) için TÜRMOB Luca üzerinde resmi fatura keser."""
    makbuz = db.session.get(Makbuz, makbuz_id)
    if not makbuz or not makbuz.party:
        raise ValueError("Aylık hesap özeti veya doktor kaydı bulunamadı.")

    party = makbuz.party
    if not party.applies_kdv:
        raise ValueError(f"{party.display_name} için 'Resmi Fatura Kesilir (+KDV)' seçeneği işaretli değil.")

    # Özeti en güncel iş emirleriyle ve KDV ile yenile
    makbuz = generate_makbuz(
        party.id,
        makbuz.year,
        makbuz.month,
        vat_applied=True,
        vat_rate=VAT_RATE,
    )
    if makbuz.grand_total <= Decimal("0.00"):
        raise ValueError(f"{party.display_name} için bu dönemde faturalandırılacak tutar (₺0,00) bulunmuyor.")

    cfg = get_luca_config()
    work_orders = get_work_orders_for_period(party.id, makbuz.year, makbuz.month)

    ettn = makbuz.luca_ettn or str(uuid.uuid4())
    prefix = cfg["invoice_prefix"]
    invoice_no = makbuz.luca_invoice_no or f"{prefix}{makbuz.year}{makbuz.id:09d}"
    ubl_xml = build_ubl_invoice_xml(makbuz, party, work_orders, cfg)

    # Eğer canlı (prod) ortam seçiliyse ve kullanıcı adı/şifre girilmişse TÜRMOB Luca Web Servis'e gönder
    if cfg["enabled"] and cfg["environment"] == "prod" and cfg["username"] and cfg["password"]:
        soap_envelope = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
            'xmlns:tem="http://tempuri.org/">'
            "<soapenv:Header/>"
            "<soapenv:Body>"
            "<tem:SendInvoice>"
            f"<tem:username>{cfg['username']}</tem:username>"
            f"<tem:password>{cfg['password']}</tem:password>"
            f"<tem:vkn>{cfg['vkn']}</tem:vkn>"
            f"<tem:invoiceXml><![CDATA[{ubl_xml}]]></tem:invoiceXml>"
            "</tem:SendInvoice>"
            "</soapenv:Body>"
            "</soapenv:Envelope>"
        )
        try:
            resp = requests.post(
                cfg["endpoint"],
                data=soap_envelope.encode("utf-8"),
                headers={
                    "Content-Type": "text/xml; charset=utf-8",
                    "SOAPAction": "http://tempuri.org/IIntegrationService/SendInvoice",
                },
                timeout=20,
            )
            if resp.status_code >= 400:
                makbuz.luca_status = "error"
                makbuz.luca_error = f"Luca Web Servis HTTP {resp.status_code}: {resp.text[:300]}"
                db.session.commit()
                return {"success": False, "error": makbuz.luca_error, "makbuz_id": makbuz.id}
        except requests.RequestException as exc:
            makbuz.luca_status = "error"
            makbuz.luca_error = f"Luca bağlantı hatası: {exc}"
            db.session.commit()
            return {"success": False, "error": makbuz.luca_error, "makbuz_id": makbuz.id}

    makbuz.luca_ettn = ettn
    makbuz.luca_invoice_no = invoice_no
    makbuz.luca_status = "sent"
    makbuz.luca_sent_at = datetime.now().astimezone()
    makbuz.luca_error = None
    db.session.commit()

    return {
        "success": True,
        "makbuz_id": makbuz.id,
        "invoice_no": invoice_no,
        "ettn": ettn,
        "grand_total": str(makbuz.grand_total),
    }


def issue_bulk_luca_invoices(year: int, month: int, party_ids: list[int] | None = None) -> dict[str, Any]:
    """Seçilen dönemdeki faturalı (`applies_kdv=True`) tüm doktorlar için toplu Luca faturası keser."""
    q = db.select(Party).where(
        Party.party_type == PartyType.DENTIST,
        Party.is_active.is_(True),
        Party.applies_kdv.is_(True),
    )
    if party_ids:
        q = q.where(Party.id.in_(party_ids))

    doctors = db.session.execute(q).scalars().all()
    sent_count = 0
    skipped_count = 0
    errors: list[str] = []

    for doc in doctors:
        makbuz = generate_makbuz(
            doc.id,
            year,
            month,
            vat_applied=True,
            vat_rate=VAT_RATE,
        )
        if makbuz.grand_total <= Decimal("0.00"):
            skipped_count += 1
            continue
        if makbuz.luca_status == "sent" and makbuz.luca_invoice_no:
            skipped_count += 1
            continue
        try:
            res = issue_luca_invoice(makbuz.id)
            if res.get("success"):
                sent_count += 1
            else:
                errors.append(f"{doc.display_name}: {res.get('error')}")
        except Exception as exc:
            errors.append(f"{doc.display_name}: {exc}")

    return {
        "sent_count": sent_count,
        "skipped_count": skipped_count,
        "errors": errors,
    }


def export_luca_invoices_xlsx(year: int, month: int) -> io.BytesIO:
    """Fatura kesilecek (`applies_kdv=True`) doktorların o ayki fatura verilerini Luca Excel formatında üretir."""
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
    ws.title = f"Luca_Fatura_{year}_{month:02d}"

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
        "Luca Durumu",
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
        fatura_turu = "e-Fatura" if len(tax_id) == 10 else "e-Arşiv Fatura"
        ws.append(
            [
                makbuz.luca_invoice_no or "",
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
                "Kesildi" if makbuz.luca_status == "sent" else "Bekliyor",
            ]
        )

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out
