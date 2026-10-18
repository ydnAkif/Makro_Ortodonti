import json
from datetime import date, datetime
from decimal import Decimal

from app.extensions import db
from app.models.models import AuditLog, Makbuz, Notification, NotificationRead, Party, Settings, WorkOrder
from app.services.audit_service import format_audit_log, get_recent_audit_logs
from app.services.notification_service import last_checked_at
from conftest import login


def test_catalogue_audit_is_readable_even_when_legacy_json_is_broken():
    raw = json.dumps(
        [
            {"id": 42, "name": "Beyazlatma Plağı", "price": 1100, "currency": "TL"},
            {"id": 33, "name": "Bionatör (Açık-Kapalı)", "price": 2700, "currency": "TL"},
        ]
    )
    row = AuditLog(
        action="create", entity_type="WorkOrder", changes_json=json.dumps({"apparatus_type": {"new": [raw]}})
    )
    title = format_audit_log(row)["title"]
    assert title == "Yeni iş emri: Beyazlatma Plağı, Bionatör (Açık-Kapalı)"
    for bad in ('[{"price": 1100', '{"id": 42}', '[{"name": {"id":42}}]'):
        row.changes_json = json.dumps({"apparatus_type": {"new": [bad]}})
        title = format_audit_log(row)["title"]
        assert "price" not in title and "id" not in title and "{" not in title


def test_real_order_activity_has_identity_context_and_survives_deletion(app, client):
    login(client, "admin", "admin-pass")
    response = client.post(
        "/parties/1/work-orders/add",
        data={
            "work_date": date.today().isoformat(),
            "patient_name": "Kurgu Hareket Hastası",
            "apparatus_type": json.dumps([{"name": "Kurgu Plak", "price": 100, "currency": "TL"}]),
            "apparatus_price": "100",
            "extra_price": "0",
        },
    )
    assert response.status_code == 302
    with app.app_context():
        wo = db.session.scalar(db.select(WorkOrder).where(WorkOrder.patient_name == "Kurgu Hareket Hastası"))
        row = db.session.scalar(
            db.select(AuditLog).where(AuditLog.entity_type == "WorkOrder", AuditLog.action == "create")
        )
        assert row.entity_id == str(wo.id)
        events = get_recent_audit_logs(50)
        event = next(e for e in events if e["entity_type"] == "WorkOrder")
        assert "Dr. Ayse Yilmaz" in event["title"] and "Kurgu Hareket Hastası" in event["title"]
        assert "Kurgu Plak" in event["title"]
        assert event["target_url"] == f"/parties/1/work-orders/{wo.id}/edit"
        assert not any(e["entity_type"] == "Makbuz" for e in events)
        db.session.delete(wo)
        db.session.commit()
        deleted = next(e for e in get_recent_audit_logs(50) if e["entity_type"] == "WorkOrder")
        assert "silindi" in deleted["title"] and "Kurgu Hareket Hastası" in deleted["title"]
        assert deleted["target_url"] == "/parties/work-orders"


def test_legacy_summary_activity_resolves_doctor_and_exact_period(app):
    with app.app_context():
        summary = Makbuz(party_id=1, year=2026, month=8, subtotal=100, grand_total=100)
        db.session.add(summary)
        db.session.commit()
        db.session.add(
            AuditLog(
                entity_type="Makbuz",
                action="update",
                entity_id=str(summary.id),
                changes_json='{"status":{"new":["sent"]}}',
            )
        )
        db.session.commit()
        event = get_recent_audit_logs(1)[0]
        assert event["title"] == "Hesap özeti güncellendi: Dr. Ayse Yilmaz · 08/2026"
        assert event["target_url"] == "/makbuzlar/1?year=2026&month=8"


def test_activity_hides_technical_rows_and_groups_receipt_allocations(app):
    with app.app_context():
        db.session.add_all(
            [
                AuditLog(
                    entity_type="Receipt",
                    entity_id="987",
                    action="create",
                    request_id="one-payment",
                    changes_json='{"amount":{"new":["500"]}}',
                ),
                AuditLog(entity_type="Receipt", entity_id="987", action="update", request_id="one-payment"),
                AuditLog(entity_type="MakbuzPayment", action="create", request_id="one-payment"),
                AuditLog(entity_type="PartyPayment", action="create", request_id="one-payment"),
                AuditLog(entity_type="NotificationRead", action="create"),
                AuditLog(entity_type="DispatchRun", action="update"),
                AuditLog(
                    entity_type="Settings",
                    action="update",
                    changes_json='{"key":{"new":["notifications_last_checked_at"]}}',
                ),
            ]
        )
        db.session.commit()
        events = get_recent_audit_logs(50)
        assert [e["entity_type"] for e in events].count("Receipt") == 1
        assert not any(
            e["entity_type"] in {"MakbuzPayment", "PartyPayment", "NotificationRead", "DispatchRun"} for e in events
        )
        assert all("notifications_last_checked_at" not in e["title"] for e in events)
        assert (
            db.session.scalar(db.select(db.func.count(AuditLog.id)).where(AuditLog.entity_type == "NotificationRead"))
            == 1
        )


def test_inline_notification_read_is_idempotent_and_per_user(app, client):
    login(client, "admin", "admin-pass")
    with app.app_context():
        note = Notification(source_key="test:v75", kind="backup", title="Kurgu yedek uyarısı", target_url="/settings/")
        db.session.add(note)
        db.session.commit()
        nid = note.id
    for _ in range(2):
        response = client.post(f"/notifications/{nid}/read", headers={"Accept": "application/json"})
        assert response.json == {"id": nid, "is_read": True, "count": 0}
    with app.app_context():
        assert (
            db.session.scalar(
                db.select(db.func.count(NotificationRead.user_id)).where(NotificationRead.notification_id == nid)
            )
            == 1
        )
    client.post("/logout")
    login(client, "staff", "staff-pass")
    assert "1 okunmamış" in client.get("/").get_data(as_text=True)
    assert (
        client.post(f"/notifications/{nid}/read", data={"unread": "1"}, headers={"Accept": "application/json"}).json[
            "count"
        ]
        == 1
    )


def test_notifications_check_time_and_local_redirects(app, client):
    login(client, "admin", "admin-pass")
    assert "Uyarılar henüz denetlenmedi" in client.get("/notifications/").get_data(as_text=True)
    for target in (
        "https://example.org/",
        "//example.org",
        "http://localhost//example.org",
        "http://[broken",
        "/\\example.org",
    ):
        response = client.post("/notifications/refresh", headers={"Referer": target})
        assert response.location == "/notifications/"
    with app.app_context():
        assert isinstance(last_checked_at(), datetime)
        checked = db.session.scalar(db.select(Settings).where(Settings.key == "notifications_last_checked_at"))
        checked.value = "broken"
        db.session.commit()
        assert last_checked_at() is None


def test_pending_doctors_group_periods_without_double_counting_opening_debt(app, client):
    login(client, "admin", "admin-pass")
    with app.app_context():
        party = db.session.get(Party, 1)
        party.previous_balance = Decimal("200")
        party.tax_id = "1234567890"
        db.session.add_all([Makbuz(party_id=1, year=2026, month=m, subtotal=100, grand_total=100) for m in (8, 9)])
        db.session.commit()
    html = client.get("/payments/?search=1234567890").get_data(as_text=True)
    primary = html.split('id="period-bulk-actions"')[0]
    assert primary.count('data-pending-doctor="1"') == 1
    assert primary.count('href="/payments/collect?party_id=1"') == 1
    assert "₺400,00" in primary and "2 açık dönem ve açılış borcu" in primary
    assert "08/2026" in primary and "09/2026" in primary
    filtered = client.get("/payments/?search=missing-doctor").get_data(as_text=True)
    assert 'data-pending-doctor="1"' not in filtered
