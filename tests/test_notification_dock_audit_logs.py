from __future__ import annotations

import json
from datetime import datetime
from app.extensions import db
from app.models.models import AuditLog
from app.services.audit_service import format_audit_log
from conftest import login


def test_format_audit_log_handles_edge_cases():
    # Corrupt or empty changes_json
    log = AuditLog(
        actor_username="system",
        action="update",
        entity_type="UnknownEntity",
        entity_id="99",
        occurred_at=datetime(2026, 10, 18, 12, 0),
        changes_json="invalid json",
    )
    formatted = format_audit_log(log)
    assert formatted["actor"] == "system"
    assert formatted["entity_label"] == "UnknownEntity"
    assert "güncellendi" in formatted["title"]
    assert formatted["time_display"] == "18.10.2026 12:00"

    # None occurred_at
    log_no_time = AuditLog(
        actor_username=None,
        action="create",
        entity_type=None,
        occurred_at=None,
        changes_json=None,
    )
    formatted_no_time = format_audit_log(log_no_time)
    assert formatted_no_time["actor"] == "Sistem"
    assert formatted_no_time["time_display"] == ""


def test_format_audit_log_entities():
    # Settings: WhatsApp toggle
    log_wa_off = AuditLog(
        actor_username="admin",
        action="update",
        entity_type="Settings",
        entity_id="1",
        occurred_at=datetime(2026, 10, 18, 14, 0),
        changes_json=json.dumps({"key": {"new": ["whatsapp_auto_send_makbuz"]}, "value": {"new": ["false"]}}),
    )
    res_wa_off = format_audit_log(log_wa_off)
    assert res_wa_off["title"] == "WhatsApp otomatik gönderim kapatıldı"
    assert res_wa_off["target_url"] == "/settings/"

    log_wa_on = AuditLog(
        actor_username="admin",
        action="update",
        entity_type="Settings",
        entity_id="1",
        occurred_at=datetime(2026, 10, 18, 14, 5),
        changes_json=json.dumps({"key": {"new": ["whatsapp_auto_send_makbuz"]}, "value": {"new": ["true"]}}),
    )
    res_wa_on = format_audit_log(log_wa_on)
    assert res_wa_on["title"] == "WhatsApp otomatik gönderim açıldı"

    # Settings: Clinic name
    log_clinic = AuditLog(
        actor_username="admin",
        action="update",
        entity_type="Settings",
        entity_id="2",
        occurred_at=datetime(2026, 10, 18, 14, 10),
        changes_json=json.dumps({"key": {"new": ["clinic_name"]}}),
    )
    res_clinic = format_audit_log(log_clinic)
    assert "Klinik adı" in res_clinic["title"]

    # PartyPayment: collection
    log_pay = AuditLog(
        actor_username="admin",
        action="create",
        entity_type="PartyPayment",
        entity_id="5",
        occurred_at=datetime(2026, 10, 18, 14, 15),
        changes_json=json.dumps({"amount": {"new": ["2500.50"]}}),
    )
    res_pay = format_audit_log(log_pay)
    assert "2.500,50 ₺" in res_pay["title"]
    assert res_pay["target_url"] == "/payments/"
    assert res_pay["entity_label"] == "Tahsilat"

    # WorkOrder: new work order
    log_wo = AuditLog(
        actor_username="admin",
        action="create",
        entity_type="WorkOrder",
        entity_id="12",
        occurred_at=datetime(2026, 10, 18, 14, 20),
        changes_json=json.dumps(
            {
                "apparatus_type": {"new": ["Monoblok"]},
            }
        ),
    )
    res_wo = format_audit_log(log_wo)
    assert "Monoblok" in res_wo["title"]
    assert "#12" not in res_wo["title"]
    assert res_wo["target_url"] == "/parties/work-orders"

    # Party: new doctor
    log_doc = AuditLog(
        actor_username="admin",
        action="create",
        entity_type="Party",
        entity_id="7",
        occurred_at=datetime(2026, 10, 18, 14, 25),
        changes_json=json.dumps({"name": {"new": ["Dr. Fatma Sezen"]}}),
    )
    res_doc = format_audit_log(log_doc)
    assert "Dr. Fatma Sezen" in res_doc["title"]
    assert "Yeni doktor eklendi" in res_doc["title"]
    assert res_doc["target_url"] == "/parties/7"


def test_notification_dock_renders_tabs_and_audit_logs(client, app):
    login(client, "admin", "admin-pass")
    with app.app_context():
        # Create some audit logs
        db.session.add(
            AuditLog(
                actor_username="admin",
                action="update",
                entity_type="Settings",
                entity_id="1",
                occurred_at=datetime.now(),
                changes_json=json.dumps(
                    {
                        "key": {"new": ["whatsapp_auto_send_makbuz"]},
                        "value": {"new": ["false"]},
                    }
                ),
            )
        )
        db.session.add(
            AuditLog(
                actor_username="admin",
                action="create",
                entity_type="PartyPayment",
                entity_id="101",
                occurred_at=datetime.now(),
                changes_json=json.dumps({"amount": {"new": ["1750.00"]}}),
            )
        )
        db.session.commit()

    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Both tabs exist in bell dock
    assert "Uyarılar" in html
    assert "Son Hareketler" in html

    # Auto close outside is set
    assert 'data-bs-auto-close="outside"' in html

    # Audit logs appear
    assert "WhatsApp otomatik gönderim kapatıldı" in html
    assert "1.750,00 ₺" in html

    # Admin sees link to privacy audit
    assert "/privacy/audit" in html
    assert "Tüm denetim kayıtlarını gör" in html


def test_notification_dock_staff_view(client, app):
    login(client, "staff", "staff-pass")
    with app.app_context():
        db.session.add(
            AuditLog(
                actor_username="staff",
                action="create",
                entity_type="WorkOrder",
                entity_id="202",
                occurred_at=datetime.now(),
                changes_json=json.dumps({"patient_name": {"new": ["Ali Veli"]}}),
            )
        )
        db.session.commit()

    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Both tabs exist
    assert "Uyarılar" in html
    assert "Son Hareketler" in html
    assert "Yeni iş emri: Ali Veli" in html

    # Staff does NOT have privacy.audit, so link to /privacy/audit is hidden
    assert "Tüm denetim kayıtlarını gör" not in html
    assert "Son 10 sistem işlemi" in html


def test_notifications_page_with_hareketler_tab(client, app):
    login(client, "admin", "admin-pass")
    with app.app_context():
        db.session.add(
            AuditLog(
                actor_username="admin",
                action="create",
                entity_type="Party",
                entity_id="303",
                occurred_at=datetime.now(),
                changes_json=json.dumps({"name": {"new": ["Dr. Oya Basar"]}}),
            )
        )
        db.session.commit()

    # Normal notifications page
    resp1 = client.get("/notifications/")
    assert resp1.status_code == 200
    html1 = resp1.get_data(as_text=True)
    assert "Tümü" in html1
    assert "Son Hareketler" in html1

    # Hareketler tab
    resp2 = client.get("/notifications/?tab=hareketler")
    assert resp2.status_code == 200
    html2 = resp2.get_data(as_text=True)
    assert "Yeni doktor eklendi: Dr. Oya Basar" in html2
    assert "/parties/303" in html2


def test_end_to_end_setting_change_in_notification_dock(client, app):
    login(client, "admin", "admin-pass")

    # Change whatsapp_auto_send_makbuz setting to false
    post_resp = client.post("/settings/update", data={"whatsapp_auto_send_makbuz": "false"})
    assert post_resp.status_code == 302

    # View page with notification dock
    resp = client.get("/settings/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Verify Son Hareketler tab contains the updated setting
    assert "Son Hareketler" in html
    assert "WhatsApp otomatik gönderim kapatıldı" in html


def test_format_audit_log_additional_entities():
    # Exchange rate with eur_to_try
    log_rate = AuditLog(
        actor_username="admin",
        action="create",
        entity_type="ExchangeRate",
        entity_id="1",
        occurred_at=datetime.now(),
        changes_json=json.dumps({"eur_to_try": {"new": ["38.4520"]}}),
    )
    res_rate = format_audit_log(log_rate)
    assert "38.4520 ₺" in res_rate["title"]
    assert res_rate["target_url"] == "/settings/#exchange-settings"

    # WhatsApp payment reminder toggle
    log_reminder = AuditLog(
        actor_username="admin",
        action="update",
        entity_type="Settings",
        entity_id="2",
        occurred_at=datetime.now(),
        changes_json=json.dumps({"key": {"new": ["whatsapp_payment_reminders"]}, "value": {"new": ["true"]}}),
    )
    res_reminder = format_audit_log(log_reminder)
    assert res_reminder["title"] == "WhatsApp ödeme hatırlatıcı açıldı"

    # Makbuz with party_id
    log_makbuz = AuditLog(
        actor_username="admin",
        action="create",
        entity_type="Makbuz",
        entity_id="15",
        occurred_at=datetime.now(),
        changes_json=json.dumps({"party_id": {"new": [42]}}),
    )
    res_makbuz = format_audit_log(log_makbuz)
    assert res_makbuz["target_url"] == "/makbuzlar/42"
    assert "#15" not in res_makbuz["title"]

    # WorkOrder URL points to /parties/work-orders (not 404 /work-orders)
    log_wo = AuditLog(
        actor_username="admin",
        action="create",
        entity_type="WorkOrder",
        entity_id="88",
        occurred_at=datetime.now(),
        changes_json=json.dumps({"apparatus_type": {"new": ["Retainer"]}}),
    )
    res_wo = format_audit_log(log_wo)
    assert res_wo["target_url"] == "/parties/work-orders"


def test_notification_refresh_redirects_to_referrer(client, app):
    login(client, "admin", "admin-pass")
    resp = client.post("/notifications/refresh", headers={"Referer": "/settings/"})
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/settings/"
