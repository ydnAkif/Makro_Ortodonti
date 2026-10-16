"""Tests for the legacy EUR invoice domain service (`app.services.invoice_service`).

This module predates the makbuz account-statement flow and is still reachable
through the EUR invoicing paths, so its validation branches and legacy
`create_invoice_from_treatments` entry point need explicit coverage.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.extensions import db
from app.models.models import (
    ExchangeRate,
    InvoiceItem,
    InvoiceItemType,
    Party,
    PartyType,
    PatientTreatment,
    Settings,
    Treatment,
    money,
)
from app.services.invoice_service import InvoiceService, _normalize_item


# ============================================================
# _normalize_item — validation boundaries
# ============================================================


class TestNormalizeItem:
    def test_blank_description_rejected(self):
        with pytest.raises(ValueError, match="açıklaması boş olamaz"):
            _normalize_item({"description": "   ", "quantity": 1, "unit_price_eur": 10})

    @pytest.mark.parametrize("quantity", [0, -3])
    def test_non_positive_quantity_rejected(self, quantity):
        with pytest.raises(ValueError, match="Miktar sıfırdan büyük olmalıdır"):
            _normalize_item({"description": "Kalem", "quantity": quantity, "unit_price_eur": 10})

    def test_negative_unit_price_rejected(self):
        with pytest.raises(ValueError, match="negatif olamaz"):
            _normalize_item({"description": "Kalem", "quantity": 1, "unit_price_eur": -1})

    @pytest.mark.parametrize("vat_rate", [-1, 101])
    def test_vat_rate_out_of_range_rejected(self, vat_rate):
        with pytest.raises(ValueError, match="0 ile 100 arasında"):
            _normalize_item({"description": "Kalem", "quantity": 1, "unit_price_eur": 10, "vat_rate": vat_rate})

    def test_percent_discount_above_hundred_rejected(self):
        with pytest.raises(ValueError, match="Yüzde iskonto 100"):
            _normalize_item(
                {
                    "description": "Kalem",
                    "quantity": 1,
                    "unit_price_eur": 10,
                    "discount_type": "percent",
                    "discount_value": 150,
                }
            )

    def test_amount_discount_above_line_total_rejected(self):
        with pytest.raises(ValueError, match="satır tutarını"):
            _normalize_item(
                {
                    "description": "Kalem",
                    "quantity": 2,
                    "unit_price_eur": 10,
                    "discount_type": "amount",
                    "discount_value": 50,
                }
            )

    def test_valid_item_is_coerced_to_typed_values(self):
        normalized = _normalize_item(
            {
                "description": "  Nance aparey  ",
                "quantity": "3",
                "unit_price_eur": "12.345",
                "vat_rate": "20",
                "discount_type": "percent",
                "discount_value": "10",
                "item_type": "TREATMENT",
            }
        )
        assert normalized["description"] == "Nance aparey"
        assert normalized["quantity"] == 3
        assert normalized["unit_price_eur"] == Decimal("12.35")
        assert normalized["vat_rate"] == Decimal("20.00")
        assert normalized["item_type"] is InvoiceItemType.TREATMENT

    def test_defaults_are_applied_when_omitted(self):
        normalized = _normalize_item({"description": "Kalem", "unit_price_eur": 5})
        assert normalized["quantity"] == 1
        assert normalized["vat_rate"] == Decimal("0.00")
        assert normalized["discount_type"] is None
        assert normalized["discount_value"] == Decimal("0.00")
        assert normalized["item_type"] is InvoiceItemType.TREATMENT


# ============================================================
# InvoiceService number + exchange-rate helpers
# ============================================================


class TestInvoiceNumberAndRate:
    def test_number_uses_configured_prefix_and_increments(self, app):
        with app.app_context():
            db.session.execute(db.update(Settings).where(Settings.key == "invoice_prefix").values(value="LAB"))
            db.session.execute(db.update(Settings).where(Settings.key == "invoice_next_number").values(value="40"))
            db.session.commit()

            first = InvoiceService.generate_invoice_number(db.session, date(2026, 5, 4))
            second = InvoiceService.generate_invoice_number(db.session, date(2026, 5, 4))
            db.session.commit()

            # The UPDATE ... RETURNING bumps the stored counter and hands back
            # the post-increment value, so the first issue is the stored one.
            assert first == "LAB-2026-0040"
            assert second == "LAB-2026-0041"

    def test_missing_counter_raises_instead_of_reusing_number(self, app):
        with app.app_context():
            db.session.execute(db.delete(Settings).where(Settings.key == "invoice_next_number"))
            db.session.commit()
            with pytest.raises(RuntimeError, match="invoice_next_number"):
                InvoiceService.generate_invoice_number(db.session, date(2026, 5, 4))

    def test_rate_picks_latest_at_or_before_date(self, app):
        with app.app_context():
            db.session.add(ExchangeRate(rate_date=date(2026, 3, 1), eur_to_try=Decimal("30.0000"), source="ecb"))
            db.session.add(ExchangeRate(rate_date=date(2026, 5, 1), eur_to_try=Decimal("45.0000"), source="ecb"))
            db.session.commit()

            assert InvoiceService.get_exchange_rate(db.session, date(2026, 4, 9)) == Decimal("30.0000")
            assert InvoiceService.get_exchange_rate(db.session, date(2026, 5, 9)) == Decimal("45.0000")

    def test_rate_missing_raises_value_error(self, app):
        with app.app_context():
            db.session.execute(db.delete(ExchangeRate))
            db.session.commit()
            with pytest.raises(ValueError, match="No exchange rate found"):
                InvoiceService.get_exchange_rate(db.session, date(2026, 1, 1))


# ============================================================
# create_invoice
# ============================================================


class TestCreateInvoice:
    def test_empty_item_list_rejected(self, app):
        with app.app_context():
            with pytest.raises(ValueError, match="en az bir kalem"):
                InvoiceService.create_invoice(db.session, party_id=1, items=[])

    def test_unknown_party_rejected(self, app):
        with app.app_context():
            with pytest.raises(ValueError, match="Müşteri bulunamadı"):
                InvoiceService.create_invoice(
                    db.session,
                    party_id=999999,
                    items=[{"item_type": "service", "description": "X", "unit_price_eur": 10}],
                )

    def test_treatment_item_requires_existing_treatment(self, app):
        with app.app_context():
            party_id = db.session.execute(
                db.select(Party.id).where(Party.party_type == PartyType.DENTIST).limit(1)
            ).scalar_one()
            with pytest.raises(ValueError, match="geçerli bir tedavi"):
                InvoiceService.create_invoice(
                    db.session,
                    party_id=party_id,
                    items=[{"item_type": "treatment", "description": "X", "unit_price_eur": 10}],
                )

    def test_happy_path_persists_items_and_totals(self, app):
        with app.app_context():
            party_id = db.session.execute(
                db.select(Party.id).where(Party.party_type == PartyType.DENTIST).limit(1)
            ).scalar_one()
            treatment_id = db.session.execute(
                db.select(Treatment.id).where(Treatment.category == "ana_islemler").limit(1)
            ).scalar_one()

            invoice = InvoiceService.create_invoice(
                db.session,
                party_id=party_id,
                items=[
                    {
                        "item_type": "treatment",
                        "treatment_id": treatment_id,
                        "description": "Nance",
                        "quantity": 2,
                        "unit_price_eur": 50,
                        "vat_rate": 10,
                    },
                    {
                        "item_type": "service",
                        "description": "Kargo",
                        "quantity": 1,
                        "unit_price_eur": 10,
                    },
                ],
                invoice_date=date.today(),
                due_date=date.today(),
                notes="Test faturası",
            )

            assert invoice.invoice_number.startswith("MKR-")
            assert invoice.due_date == date.today()
            assert invoice.notes == "Test faturası"

            items = (
                db.session.execute(db.select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)).scalars().all()
            )
            assert len(items) == 2

            treatment_item = next(i for i in items if i.item_type == InvoiceItemType.TREATMENT)
            service_item = next(i for i in items if i.item_type == InvoiceItemType.SERVICE)
            assert treatment_item.treatment_id == treatment_id
            assert treatment_item.unit_price_try == money(treatment_item.unit_price_eur * invoice.exchange_rate)
            assert service_item.treatment_id is None
            assert invoice.total_eur > Decimal("0")


# ============================================================
# create_invoice_from_treatments (legacy path)
# ============================================================


class TestCreateInvoiceFromTreatments:
    def test_unknown_patient_treatment_rejected(self, app):
        with app.app_context():
            party_id = db.session.execute(
                db.select(Party.id).where(Party.party_type == PartyType.DENTIST).limit(1)
            ).scalar_one()
            with pytest.raises(ValueError, match="PatientTreatment 999999 not found"):
                InvoiceService.create_invoice_from_treatments(db.session, party_id=party_id, treatment_ids=[999999])
            db.session.rollback()

    def test_happy_path_uses_effective_price(self, app):
        with app.app_context():
            pt_id = db.session.execute(db.select(PatientTreatment.id).limit(1)).scalar_one()
            party_id = db.session.execute(db.select(PatientTreatment.party_id).limit(1)).scalar_one()
            expected_eur = (
                db.session.execute(db.select(PatientTreatment).where(PatientTreatment.id == pt_id))
                .scalar_one()
                .effective_price_eur
            )

            invoice = InvoiceService.create_invoice_from_treatments(
                db.session, party_id=party_id, treatment_ids=[pt_id], invoice_date=date.today()
            )

            assert invoice.invoice_number.startswith("MKR-")
            items = (
                db.session.execute(db.select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)).scalars().all()
            )
            assert len(items) == 1
            assert items[0].unit_price_eur == expected_eur
            assert items[0].item_type == InvoiceItemType.TREATMENT
