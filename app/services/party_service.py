"""Service layer for Party (Dentist/Customer) and WorkOrder domain logic."""

from __future__ import annotations

from decimal import Decimal
import json
from typing import Any, Dict

from flask import abort

from app.constants import VAT_RATE
from app.extensions import db
from app.models.models import Makbuz, Party, PartyType, RATE_SCALE, WorkOrder, money
from app.services.validation_service import (
    normalize_display_name,
    normalize_optional_text,
    parse_date,
    parse_decimal,
)
from app.services.formatting import format_tl


def _same_items(submitted: str | None, stored: str | None) -> bool:
    """Form JSON'u yeniden yazsa da aynı kalem listesi (ad, fiyat, para birimi) aynı sayılır."""
    if (submitted or "") == (stored or ""):
        return True

    def key(raw: str | None):
        items = json.loads(raw or "[]")
        return [
            (str(i.get("name", "")).strip(), parse_decimal(i.get("price", "0")), i.get("currency", "TL")) for i in items
        ]

    try:
        return key(submitted) == key(stored)
    except (ValueError, TypeError, AttributeError):
        return False


class PartyService:
    @staticmethod
    def is_period_locked(party_id: int, year: int, month: int) -> bool:
        """Tahsilat hareketi bulunan dönemler finansal tutarlılık için kilitlidir."""
        summary = db.session.execute(
            db.select(Makbuz).where(
                Makbuz.party_id == party_id,
                Makbuz.year == year,
                Makbuz.month == month,
            )
        ).scalar_one_or_none()
        return bool(summary and (summary.payment_entries or summary.collected_amount > 0))

    @staticmethod
    def _refresh_period_summary(party: Party, year: int, month: int) -> None:
        """Dönem özetini güncel iş emirleri ve doktor KDV tercihiyle yenile/oluştur."""
        from app.services.makbuz_service import generate_makbuz

        generate_makbuz(
            party.id,
            year,
            month,
            vat_applied=bool(party.applies_kdv),
            vat_rate=VAT_RATE if party.applies_kdv else Decimal("0.00"),
        )

    @staticmethod
    def get_party_or_404(party_id: int) -> Party:
        return db.get_or_404(Party, party_id)

    @staticmethod
    def get_work_order_or_404(party_id: int, wo_id: int) -> WorkOrder:
        """Fetch a work order and enforce it belongs to party_id.

        Without this check, a caller who supplies a valid wo_id that
        belongs to a *different* party bypasses that other party's
        period-lock check (the lock lookups below all key off the URL's
        party_id, not the work order's real owner).
        """
        wo = db.get_or_404(WorkOrder, wo_id)
        if wo.party_id != party_id:
            abort(404)
        return wo

    @classmethod
    def create_party(cls, form_data: Dict[str, Any]) -> Party:
        name = normalize_display_name(form_data.get("name", ""))
        if not name:
            raise ValueError("İsim alanı gereklidir.")

        party_type_str = form_data.get("party_type", PartyType.DENTIST.value)
        try:
            party_type = PartyType(party_type_str)
        except ValueError:
            party_type = PartyType.DENTIST

        prev_balance = parse_decimal(form_data.get("previous_balance", "0") or "0") or Decimal("0.00")
        if prev_balance < Decimal("0.00"):
            raise ValueError("Devreden borç negatif olamaz.")

        is_active_raw = form_data.get("is_active")
        is_active = True if is_active_raw is None else (is_active_raw == "on" or is_active_raw is True)

        notif_channel = (form_data.get("notification_channel") or "whatsapp").strip().lower()
        if notif_channel not in ("whatsapp", "email", "both"):
            notif_channel = "whatsapp"

        party = Party(
            name=name,
            party_type=party_type,
            phone=normalize_optional_text(form_data.get("phone", "")),
            email=normalize_optional_text(form_data.get("email", "")),
            address=normalize_optional_text(form_data.get("address", "")),
            tax_id=normalize_optional_text(form_data.get("tax_id", "")),
            tax_office=normalize_optional_text(form_data.get("tax_office", "")),
            billing_title=normalize_optional_text(form_data.get("billing_title", "")),
            notification_channel=notif_channel,
            notes=normalize_optional_text(form_data.get("notes", "")),
            is_active=is_active,
            applies_kdv=form_data.get("applies_kdv") == "on" or form_data.get("applies_kdv") is True,
            previous_balance=money(prev_balance),
        )
        db.session.add(party)
        db.session.commit()
        return party

    @classmethod
    def update_party(cls, party_id: int, form_data: Dict[str, Any]) -> Party:
        party = cls.get_party_or_404(party_id)
        name = normalize_display_name(form_data.get("name", ""))
        if not name:
            raise ValueError("İsim alanı gereklidir.")

        if "previous_balance" in form_data:
            prev_balance = parse_decimal(form_data.get("previous_balance", "0") or "0") or Decimal("0.00")
            if prev_balance < Decimal("0.00"):
                raise ValueError("Devreden borç negatif olamaz.")
            collected_prev = party.previous_balance_collected
            if prev_balance < collected_prev:
                raise ValueError(
                    f"Devreden borç, şimdiye kadar tahsil edilen açılış borcu tutarından ({format_tl(collected_prev)}) düşük olamaz."
                )
            party.previous_balance = money(prev_balance)

        old_applies_kdv = party.applies_kdv
        party.name = name
        party.phone = normalize_optional_text(form_data.get("phone", ""))
        party.email = normalize_optional_text(form_data.get("email", ""))
        party.address = normalize_optional_text(form_data.get("address", ""))
        if "tax_id" in form_data:
            party.tax_id = normalize_optional_text(form_data.get("tax_id", ""))
        if "tax_office" in form_data:
            party.tax_office = normalize_optional_text(form_data.get("tax_office", ""))
        if "billing_title" in form_data:
            party.billing_title = normalize_optional_text(form_data.get("billing_title", ""))
        if "notification_channel" in form_data:
            notif_channel = (form_data.get("notification_channel") or "whatsapp").strip().lower()
            if notif_channel in ("whatsapp", "email", "both"):
                party.notification_channel = notif_channel
        party.notes = normalize_optional_text(form_data.get("notes", ""))
        party.is_active = form_data.get("is_active") == "on" or form_data.get("is_active") is True
        party.applies_kdv = form_data.get("applies_kdv") == "on" or form_data.get("applies_kdv") is True

        db.session.flush()
        if party.applies_kdv != old_applies_kdv:
            makbuzlar = db.session.execute(db.select(Makbuz).where(Makbuz.party_id == party.id)).scalars().all()
            from app.services.makbuz_service import generate_makbuz

            for m in makbuzlar:
                # Tahsilat alınmış dönemler kilitlidir: geçmiş belgenin KDV'si
                # sonradan değişirse alınan ödeme toplamı aşar ve fark kaybolur.
                if m.payment_entries or m.collected_amount > 0:
                    continue
                generate_makbuz(
                    party.id,
                    m.year,
                    m.month,
                    vat_applied=bool(party.applies_kdv),
                    vat_rate=VAT_RATE if party.applies_kdv else Decimal("0.00"),
                )

        from app.services.einvoice_service import invalidate_preparation

        for summary in db.session.scalars(db.select(Makbuz).where(Makbuz.party_id == party.id)):
            invalidate_preparation(summary)
        db.session.commit()
        return party

    @classmethod
    def delete_party(cls, party_id: int) -> bool:
        party = cls.get_party_or_404(party_id)
        db.session.delete(party)
        db.session.commit()
        return True

    @staticmethod
    def _parse_work_order_money(form_data: Dict[str, Any]) -> tuple[Decimal, Decimal, Decimal | None]:
        """Parse apparatus/extra prices and the applied exchange rate.

        Uses parse_decimal (not parse_float) so entered values never make a
        string->float->Decimal round trip through binary floating point, and
        rejects negative prices — nothing upstream of this validated that.
        """
        apparatus_price = parse_decimal(form_data.get("apparatus_price", "0"))
        extra_price = parse_decimal(form_data.get("extra_price", "0") or "0")
        if apparatus_price is None or extra_price is None:
            raise ValueError("Geçerli bir aparey ve ekstra tutarı girin.")
        if apparatus_price < 0 or extra_price < 0:
            raise ValueError("Aparey ve ekstra tutarları negatif olamaz.")
        if apparatus_price + extra_price > Decimal("9999999999.99"):
            raise ValueError("İş emri tutarı izin verilen sınırı aşıyor.")

        rate = parse_decimal(form_data.get("exchange_rate_applied", ""), scale=str(RATE_SCALE))
        exchange_rate_applied = rate if rate and rate > 0 else None

        return apparatus_price, extra_price, exchange_rate_applied

    @staticmethod
    def _validate_work_order_fields(form_data: Dict[str, Any]) -> None:
        patient = normalize_display_name(form_data.get("patient_name", ""))
        if not patient or len(patient) > 200:
            raise ValueError("Hasta adı 1–200 karakter olmalıdır.")
        apparatus = str(form_data.get("apparatus_type", "")).strip()
        if not apparatus:
            raise ValueError("En az bir aparey seçin.")
        for raw in (apparatus, str(form_data.get("extra_addons", "") or "").strip()):
            if len(raw) > 16000:
                raise ValueError("İşlem listesi çok uzun.")
            if raw.startswith(("[", "{")):
                try:
                    items = json.loads(raw)
                    if not isinstance(items, list) or len(items) > 100 or (raw == apparatus and not items):
                        raise ValueError
                    for item in items:
                        if not isinstance(item, dict) or not 1 <= len(str(item.get("name", "")).strip()) <= 200:
                            raise ValueError
                        price = parse_decimal(item.get("price", ""))
                        if (
                            price is None
                            or price < 0
                            or price > Decimal("9999999999.99")
                            or item.get("currency", "TL") not in ("TL", "EUR", "USD")
                        ):
                            raise ValueError
                except (ValueError, TypeError):
                    raise ValueError("İşlem kalemleri geçersiz; işlemleri yeniden seçin.") from None
        if len(str(form_data.get("notes", "") or "")) > 4000:
            raise ValueError("Not 4000 karakteri aşamaz.")

    @classmethod
    def create_work_order(cls, party_id: int, form_data: Dict[str, Any]) -> WorkOrder:
        cls.get_party_or_404(party_id)
        work_date = parse_date(form_data.get("work_date", ""))
        if not work_date:
            raise ValueError("Geçersiz tarih.")
        cls._validate_work_order_fields(form_data)

        is_remake = form_data.get("is_remake") == "on" or form_data.get("is_remake") is True
        apparatus_price, extra_price, exchange_rate_applied = cls._parse_work_order_money(form_data)
        if is_remake and "apparatus_price" not in form_data and "extra_price" not in form_data:
            apparatus_price = Decimal("0.00")
            extra_price = Decimal("0.00")

        wo = WorkOrder(
            party_id=party_id,
            work_date=work_date,
            apparatus_type=str(form_data.get("apparatus_type", "")).strip(),
            extra_addons=normalize_optional_text(form_data.get("extra_addons", "")),
            patient_name=normalize_display_name(form_data.get("patient_name", "")),
            apparatus_price=apparatus_price,
            extra_price=extra_price,
            total_price=money(apparatus_price + extra_price),
            exchange_rate_applied=exchange_rate_applied,
            notes=normalize_optional_text(form_data.get("notes", "")),
        )
        if hasattr(wo, "is_remake"):
            wo.is_remake = is_remake
        from app.services.work_order_items import capture_pricing

        capture_pricing(wo, form_data)
        db.session.add(wo)
        db.session.flush()

        from app.services.makbuz_service import generate_makbuz

        party = cls.get_party_or_404(party_id)
        generate_makbuz(
            party_id,
            work_date.year,
            work_date.month,
            vat_applied=bool(party.applies_kdv),
            vat_rate=VAT_RATE if party.applies_kdv else Decimal("0.00"),
        )

        db.session.commit()
        return wo

    @classmethod
    def update_work_order(cls, party_id: int, wo_id: int, form_data: Dict[str, Any]) -> WorkOrder:
        cls.get_party_or_404(party_id)
        wo = cls.get_work_order_or_404(party_id, wo_id)

        work_date = parse_date(form_data.get("work_date", ""))
        if not work_date:
            raise ValueError("Geçersiz tarih.")
        cls._validate_work_order_fields(form_data)

        if work_date != wo.work_date:
            if cls.is_period_locked(party_id, work_date.year, work_date.month):
                raise PermissionError("Hedef dönemde tahsilat hareketi bulunduğu için iş emri bu tarihe taşınamaz.")

        # Formda artık "Tamir / Garanti" anahtarı yok; gelmiyorsa kayıttaki değer korunur.
        is_remake = (
            form_data.get("is_remake") == "on" or form_data.get("is_remake") is True
            if "is_remake" in form_data
            else bool(wo.is_remake)
        )
        apparatus_price, extra_price, exchange_rate_applied = cls._parse_work_order_money(form_data)
        if cls.is_period_locked(party_id, wo.work_date.year, wo.work_date.month):
            # Tahsilatlı dönemde yalnız tutarı etkilemeyen alanlar (hasta adı, not) düzeltilebilir.
            unchanged = (
                work_date == wo.work_date
                and _same_items(str(form_data.get("apparatus_type", "")).strip(), wo.apparatus_type)
                and _same_items(normalize_optional_text(form_data.get("extra_addons", "")), wo.extra_addons)
                and apparatus_price == wo.apparatus_price
                and extra_price == wo.extra_price
                and exchange_rate_applied == wo.exchange_rate_applied
                and is_remake == bool(wo.is_remake)
            )
            if not unchanged:
                raise PermissionError(
                    "Bu dönemde tahsilat hareketi bulunduğu için iş emrinin tarihi, işlemleri ve tutarı değiştirilemez; "
                    "hasta adı ve not düzeltilebilir. Tutar için önce tahsilat fişini geri alın."
                )
            wo.patient_name = normalize_display_name(form_data.get("patient_name", ""))
            wo.notes = normalize_optional_text(form_data.get("notes", ""))
            db.session.commit()
            return wo

        old_year, old_month = wo.work_date.year, wo.work_date.month
        pricing_before = (
            wo.work_date,
            wo.apparatus_type,
            wo.extra_addons,
            wo.apparatus_price,
            wo.extra_price,
            wo.exchange_rate_applied,
            wo.is_remake,
        )
        wo.work_date = work_date
        wo.apparatus_type = str(form_data.get("apparatus_type", "")).strip()
        wo.extra_addons = normalize_optional_text(form_data.get("extra_addons", ""))
        wo.patient_name = normalize_display_name(form_data.get("patient_name", ""))
        wo.apparatus_price = apparatus_price
        wo.extra_price = extra_price
        wo.total_price = money(apparatus_price + extra_price)
        wo.exchange_rate_applied = exchange_rate_applied
        wo.notes = normalize_optional_text(form_data.get("notes", ""))
        if hasattr(wo, "is_remake"):
            wo.is_remake = is_remake

        pricing_after = (
            wo.work_date,
            wo.apparatus_type,
            wo.extra_addons,
            wo.apparatus_price,
            wo.extra_price,
            wo.exchange_rate_applied,
            wo.is_remake,
        )
        if pricing_before != pricing_after or not wo.line_items_json:
            from app.services.work_order_items import capture_pricing

            capture_pricing(wo, form_data)

        db.session.flush()
        party = cls.get_party_or_404(party_id)
        cls._refresh_period_summary(party, old_year, old_month)
        if (work_date.year, work_date.month) != (old_year, old_month):
            cls._refresh_period_summary(party, work_date.year, work_date.month)
        db.session.commit()
        return wo

    @classmethod
    def delete_work_order(cls, party_id: int, wo_id: int) -> bool:
        wo = cls.get_work_order_or_404(party_id, wo_id)
        if cls.is_period_locked(party_id, wo.work_date.year, wo.work_date.month):
            raise PermissionError(
                "Bu dönemde tahsilat hareketi bulunduğu için iş emri silinemez. Önce tahsilat kaydını geri alın."
            )

        year, month = wo.work_date.year, wo.work_date.month
        db.session.delete(wo)
        db.session.flush()
        party = cls.get_party_or_404(party_id)
        cls._refresh_period_summary(party, year, month)
        db.session.commit()
        return True
