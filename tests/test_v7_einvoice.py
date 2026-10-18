"""Sağlayıcısız hazırlık; sahte sağlayıcı yalnız bu test modülündedir."""

from datetime import date
from decimal import Decimal
import json
from uuid import UUID

import pytest

from app.extensions import db
from app.models.models import EInvoiceDocument, EInvoiceSequence, Makbuz, Party, Settings
from app.services.einvoice_service import (
    EInvoiceProvider,
    ProviderResult,
    TaxpayerResult,
    missing_invoice_fields,
    next_invoice_number,
    prepare_document,
    resolve_invoice_type,
)
from app.services.party_service import PartyService
from conftest import login


class FakeProvider:
    def lookup_taxpayer(self, tax_id):
        return TaxpayerResult(registered=tax_id == "0000000000", alias="urn:mail:kurgu@example.test")

    def submit(self, document):
        return ProviderResult("accepted", document.ettn)

    def status(self, reference):
        return ProviderResult("accepted", reference)


def complete_doctor():
    party = db.session.get(Party, 1)
    party.applies_kdv = True
    party.previous_balance = Decimal("500")
    party.email = "kurgu@example.test"
    party.tax_id = "0000000000"
    party.tax_office = "Kurgu Vergi Dairesi"
    party.billing_title = "Kurgu Hekimlik"
    party.address = "Hayali Sokak 1"
    PartyService.create_work_order(
        1,
        {
            "work_date": date.today().isoformat(),
            "patient_name": "Kurgu Belge",
            "apparatus_type": "Hawley",
            "apparatus_price": "100",
        },
    )
    for key, value in {
        "tax_id": "0000000000",
        "clinic_tax_office": "Kurgu VD",
        "clinic_email": "lab@example.test",
        "clinic_address": "Kurgu Sokak",
    }.items():
        db.session.add(Settings(key=key, value=value))
    db.session.commit()
    return db.session.scalar(db.select(Makbuz).where(Makbuz.party_id == 1))


def test_neutral_document_is_draft_and_excludes_carried_debt(app, client):
    with app.app_context():
        summary = complete_doctor()
        mid = summary.id
        row = prepare_document(summary)
        db.session.commit()
        payload = json.loads(row.payload_json)
        assert payload["subtotal"] == "100.00" and payload["vat_amount"] == "10.00" and payload["payable"] == "110.00"
        assert payload["invoice_type"] == "UNRESOLVED" and "resmi fatura değildir" in payload["note"]
        assert row.invoice_no == f"MKR{date.today().year}000000001"
        assert UUID(row.ettn).version == 4
        assert summary.einvoice_sent_at is None and row.status == "prepared"
        assert prepare_document(summary).id == row.id  # Repeated confirmation updates same preparation.
        db.session.commit()
        assert db.session.scalar(db.select(db.func.count(EInvoiceDocument.id))) == 1
        assert db.session.get(EInvoiceSequence, ("MKR", date.today().year)).last_number == 1
    login(client, "admin", "admin-pass")
    html = client.get("/einvoices/").get_data(as_text=True)
    assert "Taslağı güncelle" in html and "resmi fatura değildir" in html
    response = client.post(f"/einvoices/{mid}/prepare")
    assert response.status_code == 302 and response.headers["Location"].endswith(f"/einvoices/{mid}/taslak")
    draft = client.get(f"/einvoices/{mid}/taslak").get_data(as_text=True)
    assert f"MKR{date.today().year}000000001" in draft and "₺110,00" in draft and "resmi fatura değildir" in draft
    assert "silinemez" in client.post(f"/makbuzlar/{mid}/delete", follow_redirects=True).get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Makbuz, mid) is not None
    client.post("/logout")
    login(client, "staff", "staff-pass")
    assert client.post(f"/einvoices/{mid}/prepare").status_code == 302
    assert client.get("/einvoices/").status_code == 200


def test_provider_contract_taxpayer_decision_and_numbering(app):
    provider = FakeProvider()
    assert isinstance(provider, EInvoiceProvider)
    assert resolve_invoice_type(provider, "0000000000") == "EFATURA"
    assert resolve_invoice_type(provider, "00000000000") == "EARSIV"
    assert provider.status("x").status == "accepted"
    with app.app_context():
        assert next_invoice_number(2026) == "MKR2026000000001"
        assert next_invoice_number(2026) == "MKR2026000000002"
        assert next_invoice_number(2027) == "MKR2027000000001"
        for year, prefix in ((1900, "MKR"), (2026, "x")):
            with pytest.raises(ValueError):
                next_invoice_number(year, prefix)
        db.session.get(EInvoiceSequence, ("MKR", 2026)).last_number = 999999999
        db.session.flush()
        with pytest.raises(ValueError, match="doldu"):
            next_invoice_number(2026)
        db.session.rollback()


def test_preparation_blocks_missing_invalid_and_processed_records(app, client):
    with app.app_context():
        summary = complete_doctor()
        party = summary.party
        party.applies_kdv = False
        with pytest.raises(ValueError, match="Yalnız"):
            prepare_document(summary)
        party.applies_kdv = True
        party.email = "bad"
        party.tax_id = "x"
        assert "geçerli TCKN/VKN" in missing_invoice_fields(party) and "geçerli e-posta" in missing_invoice_fields(
            party
        )
        with pytest.raises(ValueError, match="Eksik"):
            prepare_document(summary)
        party.email, party.tax_id = "kurgu@example.test", "0000000000"
        summary.einvoice_status = "sent"
        with pytest.raises(ValueError, match="İşlenmiş"):
            prepare_document(summary)
        summary.einvoice_status = None
        summary.vat_amount = Decimal("0")
        with pytest.raises(ValueError, match="KDV"):
            prepare_document(summary)
        summary.vat_amount = Decimal("10")
        db.session.scalar(db.select(Settings).where(Settings.key == "clinic_address")).value = ""
        with pytest.raises(ValueError, match="laboratuvarın"):
            prepare_document(summary)
        db.session.scalar(db.select(Settings).where(Settings.key == "clinic_address")).value = "Kurgu Sokak"
        summary.einvoice_invoice_no = "KURGU-ESKI"
        with pytest.raises(ValueError, match="Önceden"):
            prepare_document(summary)
        summary.einvoice_invoice_no = None
        party.billing_title = ""
        db.session.commit()
        mid = summary.id
    login(client, "admin", "admin-pass")
    html = client.get("/einvoices/?month=13&year=abc").get_data(as_text=True)
    assert "Eksik bilgi" in html and "Bilgileri tamamla" in html
    response = client.post(f"/einvoices/{mid}/prepare", follow_redirects=True)
    assert "Eksik veya geçersiz" in response.get_data(as_text=True)


def test_numbering_respects_migrated_legacy_numbers(app):
    with app.app_context():
        summary = Makbuz(party_id=1, year=2026, month=1, einvoice_invoice_no="MKR2026000000020")
        db.session.add(summary)
        db.session.commit()
        assert next_invoice_number(2026) == "MKR2026000000021"
        summary.einvoice_invoice_no = "MKR2026000000050"
        db.session.flush()
        assert next_invoice_number(2026) == "MKR2026000000051"
