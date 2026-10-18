"""Financial invariants found during the v7.3 review; fictional data only."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import threading
from unittest.mock import patch

import pytest
from flask_migrate import downgrade, upgrade
from sqlalchemy import event, insert

from app import create_app
from app.extensions import db
from app.models.models import AuditLog, DispatchRun, ExchangeRate, Makbuz, Party, Receipt, Settings, WorkOrder
from app.services.audit_service import format_audit_log, get_recent_audit_logs
from app.services.dispatch_service import claim_dispatch, finish_dispatch, renew_dispatch
from app.services.einvoice_service import prepare_document, preparation_is_current
from app.services.makbuz_account_service import (
    party_balance,
    record_opening_balance_payment,
    record_party_payment,
    void_receipt,
)
from app.services.makbuz_service import generate_makbuz
from app.services.party_service import PartyService
from app.services.reports_service import _wo_to_eur, _resolve_rate
from app.services.vat_service import work_order_vat
from app.services.work_order_items import line_items
from conftest import login


def order_form(amount="175", **extra):
    return dict(
        work_date=date.today().isoformat(),
        patient_name="Kurgu Fiyat Hastası",
        apparatus_type=json.dumps([dict(name="Kurgu Aparey", price=100, currency="TL")]),
        apparatus_price=amount,
        extra_price="0",
        **extra,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("patient_name", ""),
        ("patient_name", "x" * 201),
        ("apparatus_type", ""),
        ("apparatus_type", "[]"),
        ("apparatus_type", "[{broken]"),
        ("apparatus_type", '[{"name":"X","price":"NaN"}]'),
        ("apparatus_price", "abc"),
        ("apparatus_price", "10000000000"),
        ("notes", "x" * 4001),
    ],
)
def test_invalid_order_is_rejected_without_creating_financial_rows(app, client, field, value):
    login(client, "admin", "admin-pass")
    data = order_form()
    data[field] = value
    assert client.post("/parties/1/work-orders/add", data=data).status_code == 422
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(WorkOrder.id))) == 0
        assert db.session.scalar(db.select(db.func.count(Makbuz.id))) == 0


def test_frozen_lines_and_usd_reporting_survive_exchange_rate_changes(app):
    with app.app_context():
        rate = db.session.scalar(db.select(ExchangeRate))
        rate.usd_to_try = Decimal("35")
        db.session.commit()
        data = order_form("400")
        data.update(
            apparatus_type=json.dumps([dict(name="EUR kalemi", price=10, currency="EUR")]),
            extra_addons=json.dumps([dict(name="USD kalemi", price=10, currency="USD")]),
            extra_price="350",
            exchange_rate_applied="40",
        )
        wo = PartyService.create_work_order(1, data)
        original = [(line.name, line.amount) for line in line_items(wo)]
        rate.usd_to_try = Decimal("37")
        rate.eur_to_try = Decimal("50")
        db.session.commit()
        assert [(line.name, line.amount) for line in line_items(wo)] == original
        assert wo.eur_rate_applied == 40 and wo.usd_rate_applied == 35
        before = wo.line_items_json
        data["patient_name"] = "Kurgu Düzeltilmiş Hasta"
        PartyService.update_work_order(1, wo.id, data)
        assert wo.line_items_json == before and wo.total_price == 750
        usd_form = order_form("350")
        usd_form.update(
            apparatus_type=json.dumps([dict(name="USD kalemi", price=10, currency="USD")]), exchange_rate_applied="35"
        )
        usd = PartyService.create_work_order(1, usd_form)
        assert _wo_to_eur(usd) == Decimal("7.00")  # 350 / the captured EUR rate 50
        usd.eur_rate_applied = None
        assert _wo_to_eur(usd) is None
        with patch("app.services.reports_service.get_rate_for_date", return_value=None):
            assert _resolve_rate(date.today(), None) is None


def test_period_vat_survives_default_and_doctor_preference_changes(app):
    with app.app_context():
        party = db.session.get(Party, 1)
        party.applies_kdv = True
        wo = PartyService.create_work_order(1, order_form("100"))
        summary = db.session.scalar(db.select(Makbuz))
        summary.vat_rate = Decimal("20")
        summary.recalculate_totals()
        db.session.commit()
        assert summary.vat_amount == 20
        generate_makbuz(1, date.today().year, date.today().month, True, Decimal("10"))
        assert summary.vat_rate == 20
        record_party_payment(party, payment_date=date.today(), amount=Decimal("10"), method="cash")
        db.session.commit()
        PartyService.update_party(1, dict(name=party.name, phone=party.phone, is_active=True))
        assert not party.applies_kdv and summary.vat_amount == 20
        assert work_order_vat(wo) == 20


def test_cancelled_receipt_keeps_number_metadata_and_never_counts_as_cash(app, client):
    with app.app_context():
        party = db.session.get(Party, 1)
        party.previous_balance = Decimal("500")
        db.session.commit()
        receipt = record_opening_balance_payment(party, payment_date=date.today(), amount=Decimal("100"), method="cash")
        old_id, old_no = receipt.id, receipt.receipt_no
        db.session.commit()
        void_receipt(receipt, actor_id=1, reason="Kurgu hatalı giriş")
        db.session.commit()
        assert receipt.voided_at and receipt.voided_by_id == 1
        assert json.loads(receipt.allocations_json)[0]["amount"] == "100.00"
        assert party_balance(party) == 500
        assert void_receipt(receipt) == []
        new = record_opening_balance_payment(party, payment_date=date.today(), amount=Decimal("100"), method="cash")
        db.session.commit()
        assert new.receipt_no != old_no and new.receipt_no.endswith("00002")
        from app.services.cashflow_service import _collections_by_month

        assert _collections_by_month(date.today(), date.today())[(date.today().year, date.today().month)] == 100
    login(client, "admin", "admin-pass")
    html = client.get(f"/payments/receipts/{old_id}").get_data(as_text=True)
    assert "İptal edilmiş fiş" in html and "Fişi geri al" not in html
    assert client.get(f"/payments/receipts/{old_id}/pdf").data.startswith(b"%PDF")
    assert "gönderilemez" in client.post(f"/payments/receipts/{old_id}/send", follow_redirects=True).get_data(
        as_text=True
    )


def test_collection_request_key_reuses_receipt_and_rejects_changed_payload(app, client):
    with app.app_context():
        party = db.session.get(Party, 1)
        party.previous_balance = Decimal("500")
        db.session.commit()
    login(client, "admin", "admin-pass")
    data = dict(
        party_id="1",
        paid_amount="100",
        payment_method="cash",
        paid_at=date.today().isoformat(),
        request_key="kurgu-collection-key",
    )
    first = client.post("/payments/collect", data=data)
    second = client.post("/payments/collect", data=data)
    assert first.headers["Location"] == second.headers["Location"]
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Receipt.id))) == 1
        assert party_balance(db.session.get(Party, 1)) == 400
    data["paid_amount"] = "50"
    assert client.post("/payments/collect", data=data).status_code == 422


@pytest.mark.parametrize("use_keys", [True, False])
def test_parallel_collections_allocate_distinct_receipt_numbers(app, use_keys):
    with app.app_context():
        party = db.session.get(Party, 1)
        party.previous_balance = Decimal("500")
        db.session.commit()
    barrier = threading.Barrier(2)

    def collect(index):
        with app.app_context():
            party = db.session.get(Party, 1)
            barrier.wait(timeout=5)
            receipt = record_party_payment(
                party,
                payment_date=date.today(),
                amount=Decimal("100"),
                method="cash",
                request_key=f"parallel-{index}" if use_keys else None,
            )
            number = receipt.receipt_no
            db.session.commit()
            return number

    with ThreadPoolExecutor(max_workers=2) as executor:
        numbers = list(executor.map(collect, [1, 2]))
    assert len(set(numbers)) == 2
    with app.app_context():
        assert party_balance(db.session.get(Party, 1)) == 300


def test_authenticated_data_is_not_cached_but_static_assets_remain_conditional(app, client):
    login(client, "admin", "admin-pass")
    assert client.get("/parties/").headers["Cache-Control"] == "no-store, private"
    assert client.get("/api/v1/search?q=kurgu").headers["Cache-Control"] == "no-store, private"
    with client.get("/static/images/brand-mark-v6.svg") as response:
        etag = response.headers["ETag"]
    with client.get("/static/images/brand-mark-v6.svg", headers={"If-None-Match": etag}) as response:
        assert response.status_code == 304
    with client.head("/static/images/brand-mark-v6.svg") as response:
        assert response.status_code == 200 and not response.data


def test_preparation_becomes_stale_for_financial_buyer_and_seller_changes(app, client):
    with app.app_context():
        party = db.session.get(Party, 1)
        party.applies_kdv = True
        party.billing_title = "Kurgu Hekimlik"
        party.tax_id = "0000000000"
        party.tax_office = "Kurgu VD"
        party.email = "kurgu@example.test"
        party.address = "Kurgu Adres"
        for key, value in dict(
            tax_id="0000000000",
            clinic_tax_office="Kurgu VD",
            clinic_email="lab@example.test",
            clinic_address="Kurgu Adres",
        ).items():
            db.session.add(Settings(key=key, value=value))
        wo = PartyService.create_work_order(1, order_form("100"))
        summary = db.session.scalar(db.select(Makbuz))
        doc = prepare_document(summary)
        db.session.commit()
        number = doc.invoice_no
        PartyService.update_work_order(1, wo.id, order_form("200"))
        assert doc.status == summary.einvoice_status == "stale"
        assert json.loads(doc.payload_json)["payable"] == "110.00"
        prepare_document(summary)
        db.session.commit()
        assert doc.invoice_no == number and json.loads(doc.payload_json)["payable"] == "220.00"
        party.address = "Başka Kurgu Adres"
        db.session.commit()
        assert not preparation_is_current(doc, summary)
        prepare_document(summary)
        db.session.commit()
        db.session.scalar(db.select(Settings).where(Settings.key == "clinic_address")).value = "Yeni Kurgu Adres"
        db.session.commit()
        assert not preparation_is_current(doc, summary)
    login(client, "admin", "admin-pass")
    assert "Güncelleme gerekli" in client.get("/einvoices/").get_data(as_text=True)


def test_delete_audit_with_empty_values_does_not_hide_other_activity(app):
    with app.app_context():
        row = AuditLog(
            action="delete",
            entity_type="WorkOrder",
            entity_id="999",
            occurred_at=datetime.now(),
            changes_json=json.dumps({"apparatus_type": {"old": ["Kurgu"], "new": []}}),
        )
        assert "silindi" in format_audit_log(row)["title"]
        db.session.add(row)
        db.session.commit()
        assert get_recent_audit_logs(10)


def test_dispatch_claim_releases_busy_run_and_recovers_expired_lease(app):
    with app.app_context():
        assert claim_dispatch("2026-09")
        assert not claim_dispatch("2026-09")
        renew_dispatch("2026-09")
        finish_dispatch("2026-09", False, "Kuyruk meşgul")
        assert claim_dispatch("2026-09")
        row = db.session.get(DispatchRun, "2026-09")
        row.lease_until = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        db.session.commit()
        assert claim_dispatch("2026-09")
        finish_dispatch("2026-09", True)
        assert not claim_dispatch("2026-09")
        assert db.session.get(DispatchRun, "2026-09").attempts == 3


def test_scheduler_retries_busy_queue_and_only_remaining_drafts(app, monkeypatch):
    from app.services import scheduler_service as scheduler
    from app.services.makbuz_send_queue import MakbuzSendQueue
    from app.services.whatsapp_service import WhatsAppService

    class FirstDay(date):
        @classmethod
        def today(cls):
            return cls(2026, 10, 1)

    with app.app_context():
        data = order_form("100")
        data["work_date"] = "2026-09-10"
        PartyService.create_work_order(1, data)
        db.session.add(Settings(key="whatsapp_auto_send_makbuz", value="true"))
        db.session.commit()
    monkeypatch.setattr(scheduler, "date", FirstDay)
    monkeypatch.setattr(WhatsAppService, "get_status", lambda: {"connected": True})
    with patch.object(MakbuzSendQueue, "start_batch", return_value=(False, "Kuyruk meşgul")) as start:
        scheduler._auto_send_monthly_makbuzlar(app)
        scheduler._auto_send_monthly_makbuzlar(app)
        assert start.call_count == 2
    with app.app_context():
        row = db.session.get(DispatchRun, "2026-09")
        assert row.state == "pending" and row.last_error == "Kuyruk meşgul"
        summary = db.session.scalar(db.select(Makbuz))
        summary.status = Makbuz.STATUS_SENT
        summary.sent_at = datetime.now()
        db.session.commit()
    with patch.object(MakbuzSendQueue, "start_batch") as start:
        scheduler._auto_send_monthly_makbuzlar(app)
        start.assert_not_called()


def test_work_order_page_loads_only_one_page_and_exports_all(app, client):
    with app.app_context():
        data = dict(
            party_id=1,
            work_date=date.today(),
            apparatus_type="Kurgu",
            patient_name="Kurgu Sayfalama",
            apparatus_price=Decimal("10"),
            extra_price=Decimal("0"),
            total_price=Decimal("10"),
            is_remake=False,
        )
        db.session.execute(insert(WorkOrder), [data for _ in range(120)])
        db.session.commit()
    login(client, "admin", "admin-pass")
    loaded = []

    def load(row, context):
        loaded.append(row.id)

    event.listen(WorkOrder, "load", load)
    try:
        assert client.get("/parties/work-orders?view=all").status_code == 200
        assert len(loaded) == 50
        loaded.clear()
        assert client.get("/parties/work-orders/export.xlsx?view=all").status_code == 200
        assert len(loaded) == 120
    finally:
        event.remove(WorkOrder, "load", load)


def test_v73_migration_preserves_old_amounts_snapshots_and_consumed_numbers(tmp_path):
    class Config:
        TESTING = True
        SECRET_KEY = "migration-only"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'v73.db'}"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        SCHEDULER_ENABLED = False
        WHATSAPP_AUTO_CONNECT = False

    application = create_app(Config)
    with application.app_context():
        upgrade()
        downgrade(revision="20261018_04")
        db.session.execute(
            db.text(
                "INSERT INTO parties (id,party_type,name,is_active,previous_balance,applies_kdv,notification_channel,created_at,updated_at) VALUES(1,'dentist','Dr. Kurgu Migration',1,100,0,'whatsapp',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
            )
        )
        db.session.execute(
            db.text(
                "INSERT INTO work_orders (id,party_id,work_date,apparatus_type,patient_name,apparatus_price,extra_price,total_price,is_remake,created_at,updated_at) VALUES(1,1,'2026-09-10','Kurgu İş','Kurgu Hasta',175,0,175,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"
            )
        )
        db.session.execute(
            db.text(
                "INSERT INTO audit_logs (entity_type,action,occurred_at,changes_json) VALUES('Receipt','create',CURRENT_TIMESTAMP,:changes)"
            ),
            dict(changes=json.dumps({"receipt_no": {"new": ["TF-2026-00020"]}})),
        )
        db.session.commit()
        upgrade()
        wo = db.session.get(WorkOrder, 1)
        assert wo.total_price == 175 and line_items(wo)[0].amount == 175
        receipt = record_opening_balance_payment(
            db.session.get(Party, 1), payment_date=date(2026, 9, 20), amount=Decimal("10"), method="cash"
        )
        db.session.commit()
        assert receipt.receipt_no == "TF-2026-00021"
        assert db.session.execute(db.text("PRAGMA integrity_check")).scalar_one() == "ok"
        void_receipt(receipt)
        db.session.commit()
        with pytest.raises(SystemExit):
            downgrade(revision="20261018_04")
        db.session.remove()
        db.engine.dispose()
