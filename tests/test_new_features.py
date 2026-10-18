"""Yeni özelliklerin testleri:

- Makbuz toplu silme (bulk_delete_makbuzlar)
- Ayarları varsayılana sıfırlama (reset_defaults)
- Demo veri temizleme (purge_demo_data)
- Veritabanı yedekleme servisi (backup_service)
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.extensions import db
from app.models.models import (
    Makbuz,
    MakbuzPayment,
    Party,
    PartyType,
    WorkOrder,
)

from conftest import login


# ---------------------------------------------------------------------------
# Yardımcı fonksiyonlar
# ---------------------------------------------------------------------------


def _make_doctor(app, name="Dr. Test", phone="+905550000001"):
    with app.app_context():
        p = Party(party_type=PartyType.DENTIST, name=name, phone=phone)
        db.session.add(p)
        db.session.commit()
        return p.id


def _add_work_order(app, party_id, work_date=None, price=Decimal("500.00")):
    work_date = work_date or date(2026, 1, 10)
    with app.app_context():
        wo = WorkOrder(
            party_id=party_id,
            work_date=work_date,
            apparatus_type="Nance",
            patient_name="Test Hasta",
            apparatus_price=price,
            extra_price=Decimal("0.00"),
            total_price=price,
        )
        db.session.add(wo)
        db.session.commit()
        return wo.id


def _make_draft_makbuz(app, party_id, year=2026, month=1):
    """Doğrudan DB'ye taslak makbuz ekler."""
    with app.app_context():
        m = Makbuz(
            party_id=party_id,
            year=year,
            month=month,
            status=Makbuz.STATUS_DRAFT,
            subtotal=Decimal("500.00"),
            grand_total=Decimal("500.00"),
            work_order_count=1,
        )
        db.session.add(m)
        db.session.commit()
        return m.id


def _make_sent_makbuz(app, party_id, year=2026, month=2):
    with app.app_context():
        m = Makbuz(
            party_id=party_id,
            year=year,
            month=month,
            status=Makbuz.STATUS_SENT,
            subtotal=Decimal("800.00"),
            grand_total=Decimal("800.00"),
            work_order_count=1,
        )
        db.session.add(m)
        db.session.commit()
        return m.id


# ===========================================================================
# BÖLÜM 1 — Makbuz toplu silme
# ===========================================================================


class TestPartyPreviousBalance:
    def test_doctor_previous_balance_saved_from_form(self, client, app):
        login(client, "admin", "admin-pass")

        resp = client.post(
            "/parties/add",
            data={
                "name": "Dr. Borçlu Hekim",
                "phone": "+905551112233",
                "email": "borclu@example.com",
                "address": "İstanbul",
                "tax_id": "1234567890",
                "notes": "",
                "previous_balance": "125.50",
                "is_active": "on",
            },
            follow_redirects=True,
        )

        assert resp.status_code == 200

        with app.app_context():
            party = db.session.execute(db.select(Party).where(Party.name == "Dr. Borçlu Hekim")).scalar_one()
            assert party.previous_balance == Decimal("125.50")


class TestSingleDeleteMakbuz:
    def test_draft_makbuz_silinir(self, client, app):
        """Taslak makbuz başarıyla silinebilmeli."""
        login(client, "admin", "admin-pass")
        pid = _make_doctor(app, "Dr. Single Delete")
        mid = _make_draft_makbuz(app, pid, year=2026, month=4)

        resp = client.post(f"/makbuzlar/{mid}/delete", follow_redirects=True)
        assert resp.status_code == 200
        assert "Aylık hesap özeti silindi".encode() in resp.data
        with app.app_context():
            assert db.session.get(Makbuz, mid) is None

    def test_sent_makbuz_silinebilir(self, client, app):
        """Gönderilmiş makbuz tekil silme ile de silinebilmeli."""
        login(client, "admin", "admin-pass")
        pid = _make_doctor(app, "Dr. Sent Can Delete")
        mid = _make_sent_makbuz(app, pid, year=2026, month=4)

        resp = client.post(f"/makbuzlar/{mid}/delete", follow_redirects=True)
        assert resp.status_code == 200
        assert "Aylık hesap özeti silindi".encode() in resp.data
        with app.app_context():
            assert db.session.get(Makbuz, mid) is None

    def test_var_olmayan_makbuz_404_verir(self, client, app):
        """Var olmayan makbuz ID'si 404 döndürmeli."""
        login(client, "admin", "admin-pass")
        resp = client.post("/makbuzlar/99999/delete")
        assert resp.status_code == 404

    def test_tahsilat_hareketi_bulunan_ozet_silinmez(self, client, app):
        """Aylık özet silme, tahsilat geçmişini kazara yok etmemeli."""
        login(client, "admin", "admin-pass")
        pid = _make_doctor(app, "Dr. Tahsilatlı Özet")
        mid = _make_sent_makbuz(app, pid, year=2026, month=5)
        with app.app_context():
            db.session.add(
                MakbuzPayment(
                    makbuz_id=mid,
                    payment_date=date(2026, 5, 20),
                    amount=Decimal("100.00"),
                    method="cash",
                )
            )
            db.session.commit()

        resp = client.post(f"/makbuzlar/{mid}/delete", follow_redirects=True)
        assert "tahsilat hareketi var".encode() in resp.data
        with app.app_context():
            assert db.session.get(Makbuz, mid) is not None


def test_doctor_kdv_preference_applies_to_auto_created_monthly_summary(app):
    """Doktor kartındaki KDV tercihi yeni iş emrinin aylık özetine otomatik yansır."""
    from app.services.party_service import PartyService

    with app.app_context():
        doctor = Party(
            party_type=PartyType.DENTIST,
            name="Dr. Otomatik KDV",
            is_active=True,
            applies_kdv=True,
        )
        db.session.add(doctor)
        db.session.commit()
        doctor_id = doctor.id

        PartyService.create_work_order(
            doctor_id,
            {
                "work_date": "2026-07-10",
                "apparatus_type": "Nance",
                "patient_name": "KDV Hasta",
                "apparatus_price": "500",
                "extra_price": "0",
            },
        )

        summary = db.session.execute(
            db.select(Makbuz).where(
                Makbuz.party_id == doctor_id,
                Makbuz.year == 2026,
                Makbuz.month == 7,
            )
        ).scalar_one()
        assert summary.vat_applied is True
        assert summary.vat_rate == Decimal("10.00")
        assert summary.vat_amount == Decimal("50.00")
        assert summary.grand_total == Decimal("550.00")


# ===========================================================================
# BÖLÜM 2 — Ayarları varsayılana sıfırlama
# ===========================================================================


class TestBackupService:
    """backup_service modülünü doğrudan patch'leyerek test eder."""

    @pytest.fixture(autouse=True)
    def _patch_backup_dir(self, tmp_path, monkeypatch):
        """Tüm backup testleri için _backup_dir ve _db_path'i geçici klasöre yönlendir."""
        import app.services.backup_service as svc

        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()
        # Gerçek bir SQLite dosyası oluştur (in-memory olamaz, backup() dosya ister)
        fake_db = tmp_path / "fake.db"
        import sqlite3

        conn = sqlite3.connect(str(fake_db))
        conn.execute("CREATE TABLE test (id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()

        monkeypatch.setattr(svc, "_backup_dir", lambda: backup_dir)
        monkeypatch.setattr(svc, "_db_path", lambda: fake_db)
        self._backup_dir = backup_dir
        self._svc = svc

    def test_yedek_alinir_ve_dosya_olusur(self, app):
        """create_backup() gerçek bir .db dosyası oluşturmalı."""
        with app.app_context():
            dest = self._svc.create_backup()
        assert dest.exists()
        assert dest.suffix == ".db"
        assert dest.stat().st_size > 0

    def test_yedek_listesi_doner(self, app):
        """list_backups() backup klasöründeki dosyaları listeler."""
        with app.app_context():
            self._svc.create_backup()
            result = self._svc.list_backups()
        assert len(result) == 1
        assert result[0]["filename"].startswith("makroortodonti_")
        assert result[0]["size_kb"] > 0

    def test_gecersiz_dosya_adi_reddedilir(self, app):
        """get_backup_path() path traversal içeren dosya adlarını reddetmeli."""
        with app.app_context():
            assert self._svc.get_backup_path("../../etc/passwd") is None
            assert self._svc.get_backup_path("../secret.db") is None
            assert self._svc.get_backup_path("makroortodonti_20260101_020000.db") is None

    def test_eski_yedekler_temizlenir(self, app):
        """_prune_old_backups; limitin üzerindekileri siler."""
        import time

        # 5 sahte yedek dosyası oluştur (farklı mtime için kısa bekleme)
        for i in range(5):
            name = f"makroortodonti_202601{i + 1:02d}_000000.db"
            (self._backup_dir / name).write_bytes(b"SQLite")
            time.sleep(0.01)

        original_keep = self._svc.BACKUP_KEEP
        self._svc.BACKUP_KEEP = 3
        try:
            self._svc._prune_old_backups()
        finally:
            self._svc.BACKUP_KEEP = original_keep

        files = list(self._backup_dir.glob("makroortodonti_*.db"))
        assert len(files) == 3

    def test_backup_endpoint_yedek_alir(self, client, app):
        """POST /settings/backup/create yedek oluşturmalı ve başarı mesajı vermeli."""
        login(client, "admin", "admin-pass")
        resp = client.post("/settings/backup/create", follow_redirects=True)
        assert resp.status_code == 200
        assert "Yedek alındı".encode() in resp.data

    def test_download_endpoint_dosya_gonderir(self, client, app):
        """GET /settings/backup/download/<filename> geçerli yedeği indirmeli."""
        login(client, "admin", "admin-pass")
        client.post("/settings/backup/create", follow_redirects=True)

        backups = self._svc.list_backups()
        assert backups

        filename = backups[0]["filename"]
        # as_attachment=True ile send_file bir Response döndürür;
        # veri tamamlanınca Flask test istemcisi tamponı kapatır.
        with client.get(f"/settings/backup/download/{filename}") as resp:
            assert resp.status_code == 200
            data = resp.data
        assert len(data) > 0

    def test_download_gecersiz_dosya_yonlendirir(self, client, app):
        """Var olmayan yedek için flash mesajıyla liste sayfasına yönlendirmeli."""
        login(client, "admin", "admin-pass")
        resp = client.get(
            "/settings/backup/download/makroortodonti_20000101_000000.db",
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert "Yedek dosyası bulunamadı".encode() in resp.data


def test_previous_balance_reflected_in_payments_and_reports(client, app):
    """Doktorun party.previous_balance borcunun tahsilat ve rapor hesaplamalarına girdiğini doğrula."""
    login(client, "admin", "admin-pass")
    with app.app_context():
        p = Party(
            party_type=PartyType.DENTIST,
            name="Dr. Devreden Borçlu",
            phone="+905559998877",
            previous_balance=Decimal("7500.00"),
        )
        db.session.add(p)
        db.session.commit()
        party_id = p.id

    resp = client.get("/payments/?tab=summary")
    assert resp.status_code == 200
    assert "Dr. Devreden Borçlu".encode() in resp.data
    assert "7.500,00".encode() in resp.data

    from app.services.reports_service import build_doctor_summaries, build_aging_buckets

    with app.app_context():
        work_orders = db.session.execute(db.select(WorkOrder)).scalars().all()
        all_makbuzlar = db.session.execute(db.select(Makbuz)).scalars().all()
        summaries = build_doctor_summaries(date(2026, 1, 1), date(2026, 12, 31), work_orders, all_makbuzlar)
        d_summary = next(s for s in summaries if s.party_id == party_id)
        assert d_summary.previous_debt >= Decimal("7500.00")
        assert d_summary.outstanding_try >= Decimal("7500.00")

        aging = build_aging_buckets(date(2026, 12, 31), all_makbuzlar)
        assert aging[4].amount >= Decimal("7500.00")


def test_work_order_views_and_pdf_export(client, app):
    """İş emirleri sayfasında gün, ay, yıl, tümü görünümlerini ve PDF indirme çıktısını doğrula."""
    login(client, "admin", "admin-pass")

    # 1. Day view
    resp = client.get("/parties/work-orders?view=day")
    assert resp.status_code == 200
    assert "İş emirleri".encode() in resp.data
    assert "PDF İndir".encode() in resp.data

    # 2. Month view
    resp = client.get("/parties/work-orders?view=month&year=2026&month=7")
    assert resp.status_code == 200
    assert "Temmuz 2026".encode() in resp.data

    # 3. Year view
    resp = client.get("/parties/work-orders?view=year&year=2026")
    assert resp.status_code == 200
    assert "2026 Yılı".encode() in resp.data

    # 4. All view
    resp = client.get("/parties/work-orders?view=all")
    assert resp.status_code == 200
    assert "Tüm Zamanlar".encode() in resp.data

    # 5. PDF Export
    pdf_resp = client.get("/parties/work-orders/pdf?view=month&year=2026&month=7")
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert b"%PDF" in pdf_resp.data


def test_delete_doctor_with_outstanding_debt_blocked(client, app):
    """Borcu olan doktorun silinmesi/pasife alınmasının engellendiğini doğrula."""
    login(client, "admin", "admin-pass")
    with app.app_context():
        p = Party(
            party_type=PartyType.DENTIST,
            name="Dr. Borçlu Silinemez",
            previous_balance=Decimal("3500.00"),
            is_active=True,
        )
        db.session.add(p)
        db.session.commit()
        party_id = p.id

    resp = client.post(f"/parties/{party_id}/delete", follow_redirects=True)
    assert resp.status_code == 200
    assert "devreden / açık borcu bulunmaktadır".encode() in resp.data

    with app.app_context():
        party = db.get_or_404(Party, party_id)
        assert party.is_active is True


def test_makbuzlar_views_status_filters_and_pdf_export(client, app):
    """Makbuzlar sayfasında gün, ay, yıl, tümü ve durum filtreleri ile PDF indirme çıktısını doğrula."""
    login(client, "admin", "admin-pass")

    # 1. Day view
    resp = client.get("/makbuzlar?view=day")
    assert resp.status_code == 200
    assert "Hesap özeti".encode() in resp.data

    # 2. Month view
    resp = client.get("/makbuzlar?view=month&year=2026&month=7")
    assert resp.status_code == 200
    assert "Temmuz 2026".encode() in resp.data

    # 3. Year view
    resp = client.get("/makbuzlar?view=year&year=2026")
    assert resp.status_code == 200
    assert "2026 Yılı".encode() in resp.data

    # 4. All view with status filter
    resp = client.get("/makbuzlar?view=all&status_filter=draft")
    assert resp.status_code == 200
    assert "Tüm Zamanlar".encode() in resp.data

    # 5. PDF Export
    pdf_resp = client.get("/makbuzlar/pdf?view=month&year=2026&month=7")
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert b"%PDF" in pdf_resp.data
