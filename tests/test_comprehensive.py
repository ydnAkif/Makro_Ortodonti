"""Comprehensive tests covering all major application flows."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import io
import json
from urllib.parse import urlsplit

import pytest

from app.extensions import db
from app.models.models import (
    ExchangeRate,
    Makbuz,
    Party,
    PartyType,
    PaymentMethod,
    Settings,
    Treatment,
    WorkOrder,
)
from app.services.makbuz_account_service import record_payment
from app.services.makbuz_service import generate_makbuz
from conftest import login


def _make_statement(party_id, work_date, amount, vat_applied=False):
    """Tek is emri olusturup o aya ait aylik hesap ozetini (Makbuz) uretir; Makbuz id doner."""
    amount = Decimal(str(amount))
    db.session.add(
        WorkOrder(
            party_id=party_id,
            work_date=work_date,
            apparatus_type="Aparey",
            patient_name="Rapor Hastasi",
            apparatus_price=amount,
            extra_price=Decimal("0.00"),
            total_price=amount,
        )
    )
    db.session.flush()
    makbuz = generate_makbuz(
        party_id,
        work_date.year,
        work_date.month,
        vat_applied=vat_applied,
        vat_rate=Decimal("10.00") if vat_applied else Decimal("0.00"),
    )
    db.session.commit()
    return makbuz.id


def _first_dentist_id():
    return db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one().id


# ==================== AUTH ====================


def test_login_invalid_password(client):
    """Yanlis sifre ile giris yapilamaz."""
    response = client.post("/login", data={"username": "admin", "password": "wrong"})
    assert response.status_code == 200
    assert "Kullanıcı adı veya şifre hatalı" in response.get_data(as_text=True)


def test_login_invalid_username(client):
    """Var olmayan kullanici ile giris yapilamaz."""
    response = client.post("/login", data={"username": "nonexistent", "password": "x"})
    assert response.status_code == 200
    assert "Kullanıcı adı veya şifre hatalı" in response.get_data(as_text=True)


def test_logout(client):
    """Cikis yapilabilmeli."""
    login(client, "admin", "admin-pass")
    response = client.post("/logout", follow_redirects=True)
    assert response.status_code == 200


def test_unauthenticated_redirect(client):
    """Giris yapilmamis istekler login sayfasina yonlendirilmeli."""
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert "/login" in response.location


# ==================== DASHBOARD ====================


def test_dashboard_loads(client, app):
    """Dashboard sayfasi acilmali ve temel bilgileri gostermeli."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one()
        db.session.add(
            WorkOrder(
                party_id=party.id,
                work_date=date.today(),
                apparatus_type="Aparey",
                patient_name="Dashboard Test",
                apparatus_price=Decimal("100.00"),
                extra_price=Decimal("0.00"),
                total_price=Decimal("100.00"),
            )
        )
        db.session.commit()

    response = client.get("/")
    assert response.status_code == 200
    assert "Makro" in response.get_data(as_text=True)


# ==================== PATIENTS CRUD ====================


def test_patient_list(client, app):
    """Hasta listesi redirect olmali."""
    login(client, "admin", "admin-pass")
    response = client.get("/patients/", follow_redirects=False)
    assert response.status_code == 302
    assert urlsplit(response.location).path == "/parties/"


def test_patient_add(client, app):
    """Dis hekimi ekleme + otomatik Party olusturma."""
    login(client, "admin", "admin-pass")

    response = client.post(
        "/parties/add",
        data={
            "name": "Dr. Zeynep Kaya",
            "phone": "5559998877",
            "email": "zeynep@test.com",
            "is_active": "on",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.name == "Dr. Zeynep Kaya")).scalar_one()
        assert party.phone == "5559998877"
        assert party.party_type == PartyType.DENTIST


def test_patient_detail(client, app):
    """Hasta detay sayfasi redirect olmali."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        patient_id = (
            db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one().id
        )

    response = client.get(f"/patients/{patient_id}", follow_redirects=False)
    assert response.status_code == 302
    assert urlsplit(response.location).path == "/parties/"


def test_patient_edit(client, app):
    """Dis hekimi guncelleme + Party senkronizasyonu."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        patient_id = (
            db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one().id
        )

    response = client.post(
        f"/parties/{patient_id}/edit",
        data={
            "name": "Dr. Guncellenmis Hekim",
            "phone": "5550001122",
            "email": "updated@test.com",
            "is_active": "on",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        party = db.session.get(Party, patient_id)
        assert party.name == "Dr. Guncellenmis Hekim"


def test_patient_delete(client, app):
    """Dis hekimi soft-delete + Party deaktivasyonu."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        patient_id = (
            db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one().id
        )

    response = client.post(f"/parties/{patient_id}/delete", follow_redirects=False)
    assert response.status_code == 302

    with app.app_context():
        party = db.session.get(Party, patient_id)
        assert party.is_active is False


def test_patient_nested_legacy_paths_redirect_to_party_list(client, app):
    """Eski /patients/<id>/... yer imleri hekim listesine yonlendirilmeli; yazma istekleri kabul edilmemeli."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        patient_id = _first_dentist_id()

    response = client.get(f"/patients/{patient_id}/add-treatment", follow_redirects=False)
    assert response.status_code == 302
    assert urlsplit(response.location).path == "/parties/"

    response = client.post(
        f"/patients/{patient_id}/add-treatment",
        data={"treatment_id": 1, "treatment_date": date.today().isoformat(), "notes": "Test tedavi"},
        follow_redirects=False,
    )
    assert response.status_code == 405


def test_patient_paths_require_login(client, app):
    """Giris yapilmamis kullanici /patients/... adreslerinden /login'e yonlendirilmeli."""
    for path in ("/patients/", "/patients/1", "/patients/1/add-treatment"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 302
        assert urlsplit(response.location).path == "/login"


# ==================== TREATMENTS CRUD ====================


def test_treatment_list(client, app):
    """Tedavi listesi gorunmeli."""
    login(client, "admin", "admin-pass")
    response = client.get("/treatments/")
    assert response.status_code == 200
    assert "Consultation" in response.get_data(as_text=True)


def test_treatment_list_filter_category(client, app):
    """Tedavi listesi kategoriye gore filtrelenmeli."""
    login(client, "admin", "admin-pass")
    response = client.get("/treatments/?category=ekstra_islemler")
    assert response.status_code == 200
    assert "Crown" in response.get_data(as_text=True)


def test_treatment_list_search(client, app):
    """Tedavi listesi arama ile filtrelenmeli."""
    login(client, "admin", "admin-pass")
    response = client.get("/treatments/?search=Crown")
    assert response.status_code == 200


def test_treatment_add(client, app):
    """Tedavi ekleme (admin)."""
    login(client, "admin", "admin-pass")

    response = client.post(
        "/treatments/add",
        data={
            "name": "New Treatment",
            "description": "A new test treatment",
            "category": "ana_islemler",
            "price_eur": 150.00,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        t = db.session.execute(db.select(Treatment).where(Treatment.name == "New Treatment")).scalar_one()
        assert t.category == "ana_islemler"
        assert t.price_eur == 150.00


def test_treatment_edit(client, app):
    """Tedavi guncelleme (admin)."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        treatment_id = db.session.execute(db.select(Treatment).where(Treatment.name == "Consultation")).scalar_one().id

    response = client.post(
        f"/treatments/{treatment_id}/edit",
        data={
            "name": "Consultation Updated",
            "description": "Updated desc",
            "category": "ana_islemler",
            "price_eur": 75.00,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        t = db.session.get(Treatment, treatment_id)
        assert t.name == "Consultation Updated"
        assert t.price_eur == 75.00


def test_treatment_delete(client, app):
    """Tedavi soft-delete (admin)."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        treatment_id = db.session.execute(db.select(Treatment).where(Treatment.name == "Extraction")).scalar_one().id

    response = client.post(f"/treatments/{treatment_id}/delete", follow_redirects=False)
    assert response.status_code == 302

    with app.app_context():
        t = db.session.get(Treatment, treatment_id)
        assert t.is_active is False


def test_treatment_api_update(client, app):
    """Tedavi inline guncelleme API'si."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        treatment_id = db.session.execute(db.select(Treatment).where(Treatment.name == "Crown")).scalar_one().id

    response = client.post(
        "/treatments/api/update",
        data=json.dumps({"id": treatment_id, "name": "Crown Updated", "price_eur": 250.00}),
        content_type="application/json",
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert data["treatment"]["name"] == "Crown Updated"
    assert data["treatment"]["price_eur"] == 250.00


def test_treatment_api_update_invalid_id(client, app):
    """Var olmayan tedavi guncellenemez."""
    login(client, "admin", "admin-pass")

    response = client.post(
        "/treatments/api/update",
        data=json.dumps({"id": 99999, "name": "X"}),
        content_type="application/json",
    )
    assert response.status_code == 404


def test_treatment_import_xlsx(client, app):
    """XLSX dosyasindan tedavi ice aktarma."""
    login(client, "admin", "admin-pass")

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Tedavi Adi", "Kategori", "Fiyat (EUR)", "Aciklama"])
    ws.append(["Imported Treatment 1", "ana_islemler", 120.0, "Imported desc 1"])
    ws.append(["Imported Treatment 2", "ana_islemler", 300.0, "Imported desc 2"])
    ws.append(["Consultation", "ana_islemler", 55.0, "Updated via import"])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    response = client.post(
        "/treatments/import",
        data={"file": (buf, "test.xlsx")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        t1 = db.session.execute(
            db.select(Treatment).where(Treatment.name == "Imported Treatment 1")
        ).scalar_one_or_none()
        assert t1 is not None
        assert t1.price_eur == 120.0
        assert t1.category == "ana_islemler"

        t2 = db.session.execute(
            db.select(Treatment).where(Treatment.name == "Imported Treatment 2")
        ).scalar_one_or_none()
        assert t2 is not None

        consult = db.session.execute(db.select(Treatment).where(Treatment.name == "Consultation")).scalar_one()
        assert consult.price_eur == 55.0


def test_treatment_import_invalid_file(client, app):
    """Gecersiz dosya turu reddedilmeli."""
    login(client, "admin", "admin-pass")

    response = client.post(
        "/treatments/import",
        data={"file": (io.BytesIO(b"test"), "test.txt")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "desteklenir" in response.get_data(as_text=True)


# ==================== INVOICES ====================

# Not: eski Invoice CRUD rotalari kaldirildi; fatura akisi artik Makbuzlar
# uzerinden yurutuluyor (bkz. tests/test_makbuz.py).


# ==================== PAYMENTS ====================

# Not: eski hasta bazlı Invoice tahsilat testleri (test_payment_add, test_payment_delete)
# kaldırıldı; /payments artık doktor/makbuz tahsilatını yönetiyor (bkz. tests/test_makbuz.py).


# ==================== SETTINGS ====================


def test_settings_page_loads(client, app):
    """Ayarlar sayfasi acilmali."""
    login(client, "admin", "admin-pass")
    response = client.get("/settings/")
    assert response.status_code == 200


def test_settings_update_clinic_info(client, app):
    """Klinik bilgileri guncellenebilmeli."""
    login(client, "admin", "admin-pass")

    response = client.post(
        "/settings/update",
        data={
            "clinic_name": "Guncellenmis Klinik",
            "clinic_phone": "02121112233",
            "clinic_email": "info@klinik.com",
            "clinic_address": "Ankara",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        name = db.session.execute(db.select(Settings.value).where(Settings.key == "clinic_name")).scalar_one()
        assert name == "Guncellenmis Klinik"


def test_exchange_rate_add_manual(client, app):
    """Manuel kur ekleme."""
    login(client, "admin", "admin-pass")

    response = client.post(
        "/settings/exchange-rate/add",
        data={
            "rate_date": "2025-01-15",
            "eur_try_rate": "38.5000",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        rate = db.session.execute(
            db.select(ExchangeRate).where(ExchangeRate.rate_date == date(2025, 1, 15))
        ).scalar_one_or_none()
        assert rate is not None
        assert rate.eur_to_try == 38.5


# ==================== REPORTS ====================


def test_reports_page_loads(client, app):
    """Raporlar sayfasi acilmali."""
    login(client, "admin", "admin-pass")
    response = client.get("/reports/")
    assert response.status_code == 200
    assert "Raporlar" in response.get_data(as_text=True)


# ==================== PARTY SEARCH ====================


def test_party_search(client, app):
    """Kisi arama calismali."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one()

    response = client.get(f"/parties/?search={party.name}")
    assert response.status_code == 200


def test_work_order_remake_flag(client, app):
    """Tamir/garanti (is_remake) iş emri bilgisi kaydedilebilmeli."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        dentist = Party(
            party_type=PartyType.DENTIST,
            name="Dr. Garanti Hekimi",
            phone="+90 555 000 0000",
        )
        db.session.add(dentist)
        db.session.flush()

        from datetime import date
        from app.models.models import WorkOrder

        wo = WorkOrder(
            party_id=dentist.id,
            work_date=date(2026, 7, 15),
            apparatus_type="Hawley",
            patient_name="Garanti Hasta",
            is_remake=True,
        )
        db.session.add(wo)
        db.session.commit()

        saved = db.session.execute(db.select(WorkOrder).where(WorkOrder.patient_name == "Garanti Hasta")).scalar_one()
        assert saved.is_remake is True


# ==================== BUG FIX TESTS ====================


def test_party_list_enum_badges(client, app):
    """Parties listesi dogru bicimde calismali."""
    login(client, "admin", "admin-pass")

    # Create DENTIST parties (is_active must be "on" to appear in list)
    client.post(
        "/parties/add",
        data={
            "party_type": "dentist",
            "name": "Dr. Badge Test 1",
            "phone": "5559990001",
            "is_active": "on",
        },
    )
    client.post(
        "/parties/add",
        data={
            "party_type": "dentist",
            "name": "Dr. Badge Test 2",
            "phone": "5559990002",
            "is_active": "on",
        },
    )

    # All parties page
    response = client.get("/parties/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Doktorlar" in html
    assert "Dr. Badge Test 1" in html
    assert "Dr. Badge Test 2" in html


def test_payments_list_no_crash(client, app):
    """Bug #8: Odeme listesi craslamamali."""
    login(client, "admin", "admin-pass")

    response = client.get("/payments/")
    assert response.status_code == 200

    response = client.get("/payments/?method=cash")
    assert response.status_code == 200

    today = date.today()
    response = client.get(f"/payments/?start_date={today.isoformat()}&end_date={today.isoformat()}")
    assert response.status_code == 200


# ==================== UI CONTRACT TESTS ====================


def test_login_success(client):
    response = login(client, "admin", "admin-pass")
    assert response.status_code == 200
    assert "Giriş başarılı!" in response.get_data(as_text=True)


def test_ui_shell_uses_unique_mobile_navigation_target(client):
    login(client, "admin", "admin-pass")
    html = client.get("/").get_data(as_text=True)

    assert html.count('id="mobileSidebar"') == 1
    assert 'aria-controls="mobileSidebar"' in html
    assert 'href="#main-content"' in html


def test_party_form_has_unique_common_fields_and_active_default(client):
    login(client, "admin", "admin-pass")
    html = client.get("/parties/add").get_data(as_text=True)

    for field_id in ("phone", "email", "address", "tax_id"):
        assert html.count(f'id="{field_id}"') == 1
    assert 'id="is_active" name="is_active" checked' in html


# ==================== SETTINGS TESTS ====================


def test_settings_update_does_not_overwrite_unsent_fields(client, app):
    login(client, "admin", "admin-pass")

    response = client.post(
        "/settings/update",
        data={
            "clinic_name": "Yeni Klinik",
            "clinic_phone": "02120000000",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        smtp_user = db.session.execute(
            db.select(Settings.value).where(Settings.key == "smtp_username")
        ).scalar_one_or_none()
        clinic_name = db.session.execute(
            db.select(Settings.value).where(Settings.key == "clinic_name")
        ).scalar_one_or_none()

    assert smtp_user == "old-user@example.com"
    assert clinic_name == "Yeni Klinik"


def test_rate_fetch_updates_today_rate(client, app, monkeypatch):
    login(client, "admin", "admin-pass")

    def fake_fetch_rate():
        return 41.75

    monkeypatch.setattr("app.services.exchange_service.fetch_eur_try_rate", fake_fetch_rate)

    response = client.post("/settings/exchange-rate/fetch", follow_redirects=True)
    assert response.status_code == 200

    with app.app_context():
        rate = db.session.execute(
            db.select(ExchangeRate).where(ExchangeRate.rate_date == date.today())
        ).scalar_one_or_none()

    assert rate is not None
    assert rate.eur_to_try == 41.75


def test_defensive_validation_exchange_rate(client, app):
    login(client, "admin", "admin-pass")

    response = client.post(
        "/settings/exchange-rate/add",
        data={"rate_date": "2026-07-19", "eur_try_rate": "invalid-float-abc"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Geçersiz tarih veya kur değeri girildi" in response.get_data(as_text=True)

    response = client.post(
        "/settings/exchange-rate/add",
        data={"rate_date": "invalid-date", "eur_try_rate": "41.50"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Geçersiz tarih veya kur değeri girildi" in response.get_data(as_text=True)


# ==================== REPORTS TESTS ====================


def test_reports_use_payments_for_collections_without_double_counting(client, app):
    login(client, "admin", "admin-pass")

    with app.app_context():
        makbuz_id = _make_statement(_first_dentist_id(), date.today(), "2000.00")

    report = client.get("/reports/").get_data(as_text=True)
    assert "Tahsil edilen" in report
    assert "Muhasebe Raporları" in report
    assert "<span>Tahsil edilen (₺)</span><strong>₺0.00</strong>" in report
    assert "<span>Açık bakiye (₺)</span><strong>₺2,000.00</strong>" in report

    with app.app_context():
        makbuz = db.session.get(Makbuz, makbuz_id)
        record_payment(
            makbuz,
            payment_date=date.today(),
            amount=Decimal("800.00"),
            method=PaymentMethod.CASH.value,
        )
        db.session.commit()
        # Tahsilat hem MakbuzPayment satırında hem Makbuz.paid_amount alanında tutulur;
        # rapor aynı tahsilatı iki kez saymamalı.
        assert makbuz.paid_amount == Decimal("800.00")

    report_after_payment = client.get("/reports/").get_data(as_text=True)
    assert (
        "<span>Tahsil edilen (₺)</span><strong>₺800.00</strong><small>1 ödeme hareketi</small>" in report_after_payment
    )
    assert "<span>Açık bakiye (₺)</span><strong>₺1,200.00</strong>" in report_after_payment
    assert "₺1,600.00" not in report_after_payment


def test_reports_include_old_receivables_and_keep_invoice_rate_basis(client, app):
    login(client, "admin", "admin-pass")
    old_date = date.today().replace(day=1) - timedelta(days=10)

    with app.app_context():
        makbuz_id = _make_statement(_first_dentist_id(), old_date, "4000.00")
        record_payment(
            db.session.get(Makbuz, makbuz_id),
            payment_date=date.today(),
            amount=Decimal("2500.00"),
            method=PaymentMethod.CASH.value,
        )
        db.session.commit()

    # Bu ay: onceki aydan kalan 1.500 TL acik bakiye gorunur, 2.500 TL tahsilat bu doneme aittir.
    current_report = client.get("/reports/").get_data(as_text=True)
    assert "<span>Açık bakiye (₺)</span><strong>₺1,500.00</strong>" in current_report
    assert "<span>Tahsil edilen (₺)</span><strong>₺2,500.00</strong>" in current_report

    # Gecmis donem: ozet o doneme dahil, bugunku tahsilat gecmis doneme yazilmaz,
    # ancak acik bakiye (tum donemlerden kalan) hala 1.500 TL'dir.
    historical_report = client.get(f"/reports/?period=custom&start_date={old_date}&end_date={old_date}").get_data(
        as_text=True
    )
    assert "1 iş emri · 1 aylık özet" in historical_report
    assert "<span>Tahsil edilen (₺)</span><strong>₺0.00</strong><small>0 ödeme hareketi</small>" in historical_report
    assert "<span>Açık bakiye (₺)</span><strong>₺1,500.00</strong>" in historical_report


def test_reports_aging_report(client, app):
    login(client, "admin", "admin-pass")

    with app.app_context():
        _make_statement(_first_dentist_id(), date.today().replace(day=1) - timedelta(days=10), "1000.00")

    response = client.get("/reports/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Toplam açık bakiye: ₺1,000.00" in html
    assert "Devreden & Açık Borçlar" in html
    assert "Vadesi henüz gelmedi" in html
    assert "1–30 gün gecikmiş" in html
    assert "31–60 gün gecikmiş" in html
    assert "61–90 gün gecikmiş" in html
    assert "91+ gün gecikmiş" in html


def test_aging_buckets_use_outstanding_balance_of_statements_and_opening_debt(app):
    """Vade kovalari acik hesap ozeti bakiyelerini ve devreden borcu (91+ gun) dogru toplamali."""
    from app.services.reports_service import build_aging_buckets

    with app.app_context():
        party_id = _first_dentist_id()
        party = db.session.get(Party, party_id)
        party.previous_balance = Decimal("700.00")
        db.session.commit()

        # Vade = izleyen ayin 15'i; rapor bitis tarihi 2026-07-31.
        statements = {
            (2026, 7): _make_statement(party_id, date(2026, 7, 10), "100.00"),  # vade 15 Agu -> henuz gelmedi
            (2026, 6): _make_statement(party_id, date(2026, 6, 10), "200.00"),  # vade 15 Tem -> 16 gun
            (2026, 5): _make_statement(party_id, date(2026, 5, 10), "300.00"),  # vade 15 Haz -> 46 gun
            (2026, 4): _make_statement(party_id, date(2026, 4, 10), "400.00"),  # vade 15 May -> 77 gun
            (2026, 3): _make_statement(party_id, date(2026, 3, 10), "500.00"),  # vade 15 Nis -> 107 gun
            (2026, 2): _make_statement(party_id, date(2026, 2, 10), "600.00"),  # tamamen odenecek
        }
        # Nisan kismen, Subat tamamen tahsil edilir; yalnizca kalan bakiye kovaya girmeli.
        record_payment(
            db.session.get(Makbuz, statements[(2026, 4)]),
            payment_date=date(2026, 7, 1),
            amount=Decimal("150.00"),
            method=PaymentMethod.CASH.value,
        )
        record_payment(
            db.session.get(Makbuz, statements[(2026, 2)]),
            payment_date=date(2026, 7, 1),
            amount=Decimal("600.00"),
            method=PaymentMethod.TRANSFER.value,
        )
        db.session.commit()

        all_makbuzlar = db.session.execute(db.select(Makbuz).order_by(Makbuz.year, Makbuz.month)).scalars().all()
        buckets = build_aging_buckets(date(2026, 7, 31), all_makbuzlar)

    assert [(b.count, b.amount) for b in buckets] == [
        (1, Decimal("100.00")),
        (1, Decimal("200.00")),
        (1, Decimal("300.00")),
        (1, Decimal("250.00")),
        (2, Decimal("1200.00")),  # Mart ozeti (500) + acilis borcu (700)
    ]


# ==================== PAYMENT TESTS ====================
# Not: eski hasta bazlı Invoice tahsilat testleri kaldırıldı;
# /payments artık doktor/makbuz tahsilatını yönetiyor (bkz. tests/test_makbuz.py).


def test_party_work_order_totals_on_detail(client, app):
    """Doktor detay sayfasi is emri toplamlarini gostermeli."""
    login(client, "admin", "admin-pass")

    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one()
        party_id = party.id
        for i in range(2):
            db.session.add(
                WorkOrder(
                    party_id=party_id,
                    work_date=date.today(),
                    apparatus_type="Aparey",
                    patient_name=f"Hasta {i + 1}",
                    apparatus_price=Decimal("300.00"),
                    extra_price=Decimal("0.00"),
                    total_price=Decimal("300.00"),
                )
            )
        previous_month_date = date.today().replace(day=1) - timedelta(days=1)
        db.session.add(
            WorkOrder(
                party_id=party_id,
                work_date=previous_month_date,
                apparatus_type="Önceki Ay Apareyi",
                patient_name="Önceki Ay Detay Hastası",
                apparatus_price=Decimal("900.00"),
                extra_price=Decimal("0.00"),
                total_price=Decimal("900.00"),
            )
        )
        db.session.commit()

    response = client.get(f"/parties/{party_id}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "600.00" in html
    assert "Önceki Ay Detay Hastası" not in html

    previous_response = client.get(
        f"/parties/{party_id}?year={previous_month_date.year}&month={previous_month_date.month}"
    )
    assert "Önceki Ay Detay Hastası" in previous_response.get_data(as_text=True)


def test_work_order_ledger_filters_by_day_and_month(client, app):
    login(client, "admin", "admin-pass")
    today = date.today()
    previous_month_date = today.replace(day=1) - timedelta(days=1)

    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one()
        today_order = WorkOrder(
            party_id=party.id,
            work_date=today,
            apparatus_type=json.dumps(
                [
                    {"name": "Günlük Test Apareyi", "price": 500, "currency": "TL"},
                    {"name": "İkinci Test Apareyi", "price": 200, "currency": "TL"},
                ],
                ensure_ascii=False,
            ),
            extra_addons=json.dumps(
                [
                    {"name": "Test Ekstra İşlemi", "price": 100, "currency": "TL"},
                ],
                ensure_ascii=False,
            ),
            patient_name="Bugünkü Hasta",
            apparatus_price=Decimal("700"),
            extra_price=Decimal("100"),
            total_price=Decimal("800"),
            notes="Kontrol notu",
        )
        previous_order = WorkOrder(
            party_id=party.id,
            work_date=previous_month_date,
            apparatus_type="Aylık Test Apareyi",
            extra_addons="None",
            patient_name="Önceki Ay Hastası",
            notes="None",
            apparatus_price=Decimal("900"),
            extra_price=Decimal("0"),
            total_price=Decimal("900"),
        )
        db.session.add_all([today_order, previous_order])
        db.session.commit()
        party_id, today_order_id = party.id, today_order.id

    day_html = client.get("/parties/work-orders").get_data(as_text=True)
    assert "Bugünkü Hasta" in day_html
    assert "Önceki Ay Hastası" not in day_html
    assert "Günlük Test Apareyi" in day_html
    assert "İkinci Test Apareyi" in day_html
    assert "Test Ekstra İşlemi" in day_html
    assert "Kontrol notu" in day_html
    assert "₺800.00" in day_html
    assert f"/work-orders/{today_order_id}/edit" in day_html

    search_html = client.get(f"/parties/work-orders?view=day&date={today.isoformat()}&search=test+ekstra").get_data(
        as_text=True
    )
    assert "Bugünkü Hasta" in search_html
    assert "Test Ekstra İşlemi" in search_html
    assert "için 1 sonuç" in search_html

    edit_response = client.post(
        f"/parties/{party_id}/work-orders/{today_order_id}/edit",
        data={
            "work_date": today.isoformat(),
            "apparatus_type": "Düzenlenen Aparey",
            "patient_name": "Düzenlenen Hasta",
            "apparatus_price": "750",
            "extra_price": "0",
            "return_to": "work_orders",
            "return_view": "day",
            "return_date": today.isoformat(),
            "return_search": "Bugünkü Hasta",
        },
        follow_redirects=False,
    )
    assert edit_response.status_code == 302
    assert "/parties/work-orders?" in edit_response.location
    assert "search=Bug%C3%BCnk%C3%BC+Hasta" in edit_response.location

    month_html = client.get(
        f"/parties/work-orders?view=month&year={previous_month_date.year}&month={previous_month_date.month}"
    ).get_data(as_text=True)
    assert "Önceki Ay Hastası" in month_html
    assert "Bugünkü Hasta" not in month_html
    previous_row = month_html.split("Önceki Ay Hastası", 1)[1].split("</tr>", 1)[0]
    assert "workorder-line-group--extra" in previous_row
    assert ">-<" in previous_row
    assert "None" not in previous_row


def test_work_order_delete_returns_to_ledger(client, app):
    login(client, "admin", "admin-pass")
    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST).limit(1)).scalar_one()
        work_order = WorkOrder(
            party_id=party.id,
            work_date=date.today(),
            apparatus_type="Silinecek",
            patient_name="Silinecek Hasta",
            apparatus_price=Decimal("100"),
            extra_price=Decimal("0"),
            total_price=Decimal("100"),
        )
        db.session.add(work_order)
        db.session.commit()
        party_id, work_order_id = party.id, work_order.id

    response = client.post(
        f"/parties/{party_id}/work-orders/{work_order_id}/delete",
        data={
            "return_to": "work_orders",
            "return_view": "day",
            "return_date": date.today().isoformat(),
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "/parties/work-orders?" in response.location
    with app.app_context():
        assert db.session.get(WorkOrder, work_order_id) is None


# ==================== PARTY TESTS ====================


def test_party_crud_dentist_customer(client, app):
    login(client, "admin", "admin-pass")

    response = client.post(
        "/parties/add",
        data={
            "party_type": "dentist",
            "name": "DR. mehmet oz",
            "phone": "+905559876543",
            "email": "mehmet@dentist.com",
            "tax_id": "12345678901",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.name == "Dr. Mehmet Oz")).scalar_one()
        assert party.party_type == PartyType.DENTIST
        assert party.display_name == "Dr. Mehmet Oz"
        assert party.tax_id == "12345678901"


def test_party_crud_company_customer(client, app):
    login(client, "admin", "admin-pass")

    response = client.post(
        "/parties/add",
        data={
            "party_type": "dentist",
            "name": "ABC Saglik A.S.",
            "phone": "+902125551234",
            "email": "info@abc.com",
            "address": "Istanbul",
            "tax_id": "1234567890",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.name == "ABC Saglik A.S.")).scalar_one()
        assert party.party_type == PartyType.DENTIST
        assert party.display_name == "ABC Saglik A.S."


def test_editing_dentist_keeps_type_and_active_status(client, app):
    login(client, "admin", "admin-pass")

    with app.app_context():
        party = db.session.execute(db.select(Party).where(Party.party_type == PartyType.DENTIST)).scalar_one()
        party_id = party.id

    response = client.post(
        f"/parties/{party_id}/edit",
        data={
            "party_type": "dentist",
            "name": "Dr. Ayse Guncel",
            "phone": "5551112233",
            "is_active": "on",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        party = db.session.get(Party, party_id)
        assert party.party_type == PartyType.DENTIST
        assert party.is_active is True
        assert party.name == "Dr. Ayse Guncel"


# ==================== TREATMENT TESTS ====================


@pytest.mark.parametrize("price,category", [("-1", "ana_islemler"), ("nan", "ana_islemler"), ("10", "invalid")])
def test_treatment_route_rejects_invalid_financial_values(client, app, price, category):
    login(client, "admin", "admin-pass")

    with app.app_context():
        before = db.session.scalar(db.select(db.func.count(Treatment.id)))

    response = client.post(
        "/treatments/add",
        data={"name": "Invalid treatment", "category": category, "price_eur": price},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Geçersiz" in response.get_data(as_text=True) or "negatif" in response.get_data(as_text=True)

    with app.app_context():
        after = db.session.scalar(db.select(db.func.count(Treatment.id)))
        assert after == before


# ==================== SECURITY TESTS ====================


def test_smtp_password_encryption_decryption(app):
    with app.app_context():
        from app.services.security_service import encrypt_value, decrypt_value

        test_pass = "mypass123!@#"
        encrypted = encrypt_value(test_pass)
        assert encrypted != test_pass
        assert len(encrypted) > 0

        decrypted = decrypt_value(encrypted)
        assert decrypted == test_pass

        with pytest.raises(ValueError, match="Failed to decrypt"):
            decrypt_value("legacy_plaintext")

        assert encrypt_value("") == ""
        assert decrypt_value("") == ""


def test_login_rate_limiting_and_lockout(client, app):
    for _ in range(5):
        response = client.post("/login", data={"username": "admin", "password": "wrong-password"})
        assert response.status_code == 200
        assert "Kullanıcı adı veya şifre hatalı" in response.get_data(as_text=True)

    response = client.post("/login", data={"username": "admin", "password": "wrong-password"})
    assert response.status_code == 200
    assert "Çok fazla başarısız giriş denemesi" in response.get_data(as_text=True)

    response = client.post("/login", data={"username": "admin", "password": "admin-pass"})
    assert response.status_code == 200
    assert "Çok fazla başarısız giriş denemesi" in response.get_data(as_text=True)


def test_api_v1_search_and_parties_query(client, app):
    login(client, "admin", "admin-pass")
    with app.app_context():
        p = Party(party_type=PartyType.DENTIST, name="Dr. Arama Testi", phone="05559998877")
        db.session.add(p)
        db.session.flush()
        wo = WorkOrder(
            party_id=p.id,
            work_date=date.today(),
            patient_name="Hasta Arama",
            apparatus_type="Hawley",
            apparatus_price=Decimal("500.00"),
            extra_price=Decimal("0.00"),
            total_price=Decimal("500.00"),
        )
        db.session.add(wo)
        db.session.commit()

    resp = client.get("/api/v1/search?q=Arama")
    assert resp.status_code == 200
    data = resp.get_json()
    assert any("Dr. Arama Testi" in item["name"] for item in data["items"])
    assert any("Hasta Arama" in item["name"] for item in data["items"])

    resp_p = client.get("/api/v1/parties?q=Arama")
    assert resp_p.status_code == 200
    assert len(resp_p.get_json()) == 1


def test_party_reactivation_and_status_filter(client, app):
    login(client, "admin", "admin-pass")
    with app.app_context():
        p = Party(party_type=PartyType.DENTIST, name="Dr. Pasif Hekim", is_active=False)
        db.session.add(p)
        db.session.commit()
        pid = p.id

    resp_inactive = client.get("/parties/?status=inactive")
    assert resp_inactive.status_code == 200
    assert "Dr. Pasif Hekim" in resp_inactive.get_data(as_text=True)

    resp_activate = client.post(f"/parties/{pid}/activate", follow_redirects=True)
    assert resp_activate.status_code == 200
    with app.app_context():
        assert db.session.get(Party, pid).is_active is True


def test_excel_exports_and_kvkk_export(client, app):
    login(client, "admin", "admin-pass")
    with app.app_context():
        p = Party(party_type=PartyType.DENTIST, name="Dr. Export Hekim")
        db.session.add(p)
        db.session.commit()
        pid = p.id

    for url in ("/makbuzlar/export.xlsx", "/parties/work-orders/export.xlsx", "/reports/export.xlsx"):
        r = client.get(url)
        assert r.status_code == 200
        assert "spreadsheetml" in r.content_type

    kvkk_resp = client.get(f"/privacy/parties/{pid}/export")
    assert kvkk_resp.status_code == 200
    payload = kvkk_resp.get_json()
    assert payload["party"]["name"] == "Dr. Export Hekim"
    assert "work_orders" in payload
    assert "makbuzlar" in payload


def test_settings_user_management_and_password_change(client, app):
    from app.models.models import User

    login(client, "admin", "admin-pass")
    resp = client.post(
        "/settings/users/add",
        data={"username": "sekreter1", "role": "staff", "password": "staffpassword123"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        u = db.session.execute(db.select(User).where(User.username == "sekreter1")).scalar_one_or_none()
        assert u is not None
        assert u.role == "staff"
        uid = u.id

    toggle_resp = client.post(f"/settings/users/{uid}/toggle-active", follow_redirects=True)
    assert toggle_resp.status_code == 200
    with app.app_context():
        assert db.session.get(User, uid).is_active is False


def test_reports_no_double_counting_and_party_payments(app):
    from app.models.models import MakbuzPayment, PartyPayment
    from app.services.reports_service import fetch_report_data, build_period_overview

    with app.app_context():
        today = date.today()
        p = Party(
            party_type=PartyType.DENTIST,
            name="Dr. Muhasebe",
            applies_kdv=True,
            previous_balance=Decimal("1000.00"),
        )
        db.session.add(p)
        db.session.flush()
        wo = WorkOrder(
            party_id=p.id,
            work_date=today,
            patient_name="Test",
            apparatus_type="Plak",
            apparatus_price=Decimal("2000.00"),
            extra_price=Decimal("0.00"),
            total_price=Decimal("2000.00"),
        )
        m = Makbuz(
            party_id=p.id,
            year=today.year,
            month=today.month,
            subtotal=Decimal("2000.00"),
            vat_rate=Decimal("10.00"),
            vat_applied=True,
            vat_amount=Decimal("200.00"),
            grand_total=Decimal("2200.00"),
            paid_amount=Decimal("500.00"),
            status=Makbuz.STATUS_SENT,
        )
        db.session.add_all([wo, m])
        db.session.flush()
        mp = MakbuzPayment(makbuz_id=m.id, amount=Decimal("500.00"), payment_date=today)
        pp = PartyPayment(party_id=p.id, amount=Decimal("300.00"), payment_date=today)
        db.session.add_all([mp, pp])
        db.session.commit()

        start = date(today.year, today.month, 1)
        data = fetch_report_data(start, today)
        overview = build_period_overview(
            start,
            today,
            data["work_orders"],
            data["makbuzlar"],
            data["all_makbuzlar"],
        )
        # 2000 (work order) + 200 (VAT) = 2200 (not 4200!)
        assert overview.issued_try == Decimal("2200.00")
        # 500 (makbuz payment) + 300 (party payment) = 800
        assert overview.collected_try == Decimal("800.00")
        # 1700 (makbuz outstanding) + 700 (prev balance outstanding) = 2400
        assert overview.outstanding_try == Decimal("2400.00")


def test_v4_quick_add_work_order_and_fx_conversion(client, app):
    from app.models.models import ExchangeRate, Treatment

    login(client, "admin", "admin-pass")
    today = date.today()
    with app.app_context():
        p = Party(party_type=PartyType.DENTIST, name="Dr. Hızlı Defter", applies_kdv=True)
        t_eur = Treatment(name="Şeffaf Plak (EUR)", price_eur=Decimal("50.00"), currency="EUR", is_active=True)
        existing_rate = db.session.execute(
            db.select(ExchangeRate).where(ExchangeRate.rate_date == today)
        ).scalar_one_or_none()
        if existing_rate:
            existing_rate.eur_to_try = Decimal("38.0000")
            existing_rate.usd_to_try = Decimal("34.0000")
        else:
            db.session.add(
                ExchangeRate(
                    rate_date=today,
                    eur_to_try=Decimal("38.0000"),
                    usd_to_try=Decimal("34.0000"),
                    source="ecb",
                )
            )
        db.session.add_all([p, t_eur])
        db.session.commit()
        pid = p.id

    resp = client.post(
        "/parties/work-orders/quick-add",
        data={
            "party_id": str(pid),
            "work_date": today.isoformat(),
            "patient_name": "Zeynep Kaya",
            "item_name": "Şeffaf Plak (EUR)",
            "price_tl": "",  # empty -> auto-calculate 50 EUR * 38.00 = 1900.00 TL
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        wo = db.session.execute(db.select(WorkOrder).where(WorkOrder.party_id == pid)).scalar_one()
        assert wo.patient_name == "Zeynep Kaya"
        assert wo.total_price == Decimal("1900.00")


def test_v4_luca_invoice_and_excel_export(client, app):
    login(client, "admin", "admin-pass")
    today = date.today()
    with app.app_context():
        p = Party(
            party_type=PartyType.DENTIST,
            name="Dr. Luca Faturalı",
            billing_title="Dr. Luca Ortodonti Kliniği Ltd. Şti.",
            tax_id="1234567890",
            tax_office="Şişli",
            applies_kdv=True,
            notification_channel="email",
            email="luca@example.com",
        )
        db.session.add(p)
        db.session.flush()
        wo = WorkOrder(
            party_id=p.id,
            work_date=today,
            patient_name="Ali Demir",
            apparatus_type="Hawley",
            apparatus_price=Decimal("1500.00"),
            extra_price=Decimal("0.00"),
            total_price=Decimal("1500.00"),
        )
        db.session.add(wo)
        db.session.commit()
        pid = p.id

    # Bulk Luca invoice issuance for the period
    bulk_resp = client.post(
        "/makbuzlar/luca-bulk",
        data={"year": str(today.year), "month": str(today.month)},
        follow_redirects=True,
    )
    assert bulk_resp.status_code == 200

    with app.app_context():
        m = db.session.execute(
            db.select(Makbuz).where(Makbuz.party_id == pid, Makbuz.year == today.year, Makbuz.month == today.month)
        ).scalar_one()
        assert m.luca_status == "sent"
        assert m.luca_invoice_no is not None
        assert m.luca_ettn is not None

    # Luca Excel export
    xlsx_resp = client.get(f"/makbuzlar/luca-export.xlsx?year={today.year}&month={today.month}")
    assert xlsx_resp.status_code == 200
    assert "spreadsheetml" in xlsx_resp.content_type


def test_v4_dentist_self_service_portal_isolation(client, app):

    login(client, "admin", "admin-pass")
    today = date.today()
    with app.app_context():
        p1 = Party(party_type=PartyType.DENTIST, name="Dr. Portal Bir", applies_kdv=False)
        p2 = Party(party_type=PartyType.DENTIST, name="Dr. Portal İki", applies_kdv=False)
        db.session.add_all([p1, p2])
        db.session.flush()
        wo1 = WorkOrder(
            party_id=p1.id,
            work_date=today,
            patient_name="Gizli Hasta Bir",
            apparatus_type="Bionatör",
            apparatus_price=Decimal("1000.00"),
            extra_price=Decimal("0.00"),
            total_price=Decimal("1000.00"),
        )
        wo2 = WorkOrder(
            party_id=p2.id,
            work_date=today,
            patient_name="Başka Doktorun Hastası",
            apparatus_type="Twinblock",
            apparatus_price=Decimal("2500.00"),
            extra_price=Decimal("0.00"),
            total_price=Decimal("2500.00"),
        )
        db.session.add_all([wo1, wo2])
        db.session.commit()
        p1_id = p1.id

    # Admin creates portal account for p1
    acct_resp = client.post(
        f"/parties/{p1_id}/portal-account",
        data={"portal_username": "drportal1", "portal_password": "portalpassword1"},
        follow_redirects=True,
    )
    assert acct_resp.status_code == 200

    # Logout admin and try login as dentist while portal is passive (default)
    client.post("/logout")
    blocked_resp = login(client, "drportal1", "portalpassword1")
    assert blocked_resp.status_code == 200
    assert "pasif durumdadır" in blocked_resp.get_data(as_text=True).lower()

    # Admin enables portal in settings
    login(client, "admin", "admin-pass")
    enable_resp = client.post(
        "/settings/update",
        data={"portal_enabled": "true"},
        follow_redirects=True,
    )
    assert enable_resp.status_code == 200
    client.post("/logout")

    # Now dentist can login and see only their own records
    login_resp = login(client, "drportal1", "portalpassword1")
    assert login_resp.status_code == 200
    body = login_resp.get_data(as_text=True)
    assert "Gizli Hasta Bir" in body
    assert "Başka Doktorun Hastası" not in body

    # Dentist cannot access admin settings or other parties list
    forbidden = client.get("/settings/", follow_redirects=True)
    assert forbidden.status_code == 200
    assert "yetkiniz bulunmuyor" in forbidden.get_data(as_text=True).lower()
