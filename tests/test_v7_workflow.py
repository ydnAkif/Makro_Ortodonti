"""v7 kolaylıkları: güvenli önizleme, kalıcı bildirimler ve yeni hasta kopyası."""

from datetime import date, datetime, timedelta
import io

from openpyxl import Workbook
import pytest

from app.extensions import db
from app.models.models import ExchangeRate, MakbuzSendLog, Notification, NotificationRead, Party, WorkOrder
from app.services.doctor_info_import_service import apply_info_plan, build_info_plan
from app.services.notification_service import refresh_notifications, unread_count
from app.services.party_service import PartyService
from conftest import login


def workbook(rows):
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    out = io.BytesIO()
    wb.save(out)
    wb.close()
    return out.getvalue()


def test_info_import_preview_confirmation_and_stale_guard(app, client):
    content = workbook(
        [
            ["Hekim ID", "E-posta", "TCKN/VKN", "Vergi Dairesi", "Fatura Ünvanı"],
            [1, "kurgu@example.test", "0000000000", "Örnek", "Kurgu Laboratuvar"],
        ]
    )
    with app.app_context():
        plan = build_info_plan(content)
        assert not plan["errors"] and len(plan["rows"]) == 1
        assert db.session.get(Party, 1).email != "kurgu@example.test"
        with pytest.raises(ValueError, match="değişti"):
            apply_info_plan(plan, "stale")
    login(client, "staff", "staff-pass")
    assert client.get("/parties/bilgi-aktarimi").status_code == 302
    client.post("/logout")
    login(client, "admin", "admin-pass")
    assert client.get("/parties/bilgi-aktarimi").status_code == 200
    assert client.get("/parties/bilgi-aktarimi/sablon.xlsx").status_code == 200
    preview = client.post("/parties/bilgi-aktarimi", data={"file": (io.BytesIO(content), "doktor.xlsx")})
    assert "Onayla ve güncelle" in preview.get_data(as_text=True)
    with client.session_transaction() as session:
        token = session["info_import_token"]
    assert client.post("/parties/bilgi-aktarimi", data={"action": "confirm", "token": "wrong"}).status_code == 302
    result = client.post("/parties/bilgi-aktarimi", data={"action": "confirm", "token": token}, follow_redirects=True)
    assert "1 doktorun bilgileri güncellendi" in result.get_data(as_text=True)
    with app.app_context():
        doctor = db.session.get(Party, 1)
        assert doctor.email == "kurgu@example.test" and doctor.billing_title == "Kurgu Laboratuvar"
        assert doctor.phone == "5551112233"  # No unrelated field changed.
    assert client.post("/parties/bilgi-aktarimi", data={"action": "confirm", "token": token}).status_code == 302


@pytest.mark.parametrize(
    "rows, error",
    [
        ([["Doktor", "Email"], ["Yok Kurgu", "a@example.test"]], "bulunamadı"),
        ([["Doktor ID", "Email"], [1, "bad"]], "geçersiz"),
        ([["Doktor ID", "TCKN"], [1, "123"]], "geçersiz"),
        ([["Doktor ID", "Fatura Ünvanı"], [1, "=1+1"]], "geçersiz"),
        ([["Doktor ID", "Email"], [1, "a@example.test"], [1, "b@example.test"]], "birden fazla"),
        ([["Bilinmeyen"], ["a"]], "tanınmadı"),
    ],
)
def test_info_import_rejects_invalid_rows(app, rows, error):
    with app.app_context():
        plan = build_info_plan(workbook(rows))
        assert any(error in text for text in plan["errors"])
        with pytest.raises(ValueError, match="önizleme"):
            apply_info_plan(plan, plan["digest"])


def test_info_import_bad_upload_and_optimistic_concurrency(app, client):
    login(client, "admin", "admin-pass")
    for data in ({}, {"file": (io.BytesIO(b"bad"), "bad.xlsx")}):
        assert client.post("/parties/bilgi-aktarimi", data=data).status_code == 302
    content = workbook([["Doktor ID", "Email"], [1, "a@example.test"]])
    client.post("/parties/bilgi-aktarimi", data={"file": (io.BytesIO(content), "a.xlsx")})
    with client.session_transaction() as session:
        token = session["info_import_token"]
    with app.app_context():
        db.session.get(Party, 1).email = "b@example.test"
        db.session.commit()
    result = client.post("/parties/bilgi-aktarimi", data={"action": "confirm", "token": token}, follow_redirects=True)
    assert "değişti" in result.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Party, 1).email == "b@example.test"


def test_quick_note_reminder_and_copy_has_new_patient(app, client):
    with app.app_context():
        wo = PartyService.create_work_order(
            1,
            {
                "work_date": date.today().isoformat(),
                "patient_name": "Kurgu Eski Hasta",
                "apparatus_type": "Hawley",
                "apparatus_price": "100",
            },
        )
        wo_id = wo.id
    login(client, "admin", "admin-pass")
    for data in (
        {"quick_note": "x" * 281},
        {"quick_note": "x", "reminder_date": "bad"},
        {"reminder_date": date.today().isoformat()},
    ):
        assert "Not en fazla" in client.post("/parties/1/quick-note", data=data, follow_redirects=True).get_data(
            as_text=True
        )
    client.post("/parties/1/quick-note", data={"quick_note": "Kurgu arama", "reminder_date": date.today().isoformat()})
    assert "Bugün hatırlatılacaklar" in client.get("/").get_data(as_text=True)
    assert "Kurgu arama" in client.get("/parties/").get_data(as_text=True)
    copied = client.get(f"/parties/1/work-orders/{wo_id}/copy").get_data(as_text=True)
    assert 'name="patient_name" value=""' in copied and 'value="Hawley"' in copied
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(WorkOrder.id))) == 1
        db.session.get(Party, 1).is_active = False
        db.session.commit()
    assert client.get(f"/parties/1/work-orders/{wo_id}/copy").status_code == 302


def test_notification_lifecycle_per_user_reads_and_resolution(app, client, monkeypatch):
    import app.services.notification_service as svc

    monkeypatch.setattr(svc, "latest_backup_time", lambda: None)
    with app.app_context():
        db.session.execute(db.delete(ExchangeRate))
        PartyService.create_work_order(
            1,
            {
                "work_date": "2026-01-03",
                "patient_name": "Kurgu Uyarı",
                "apparatus_type": "Hawley",
                "apparatus_price": "100",
            },
        )
        db.session.add(
            MakbuzSendLog(
                batch_id="kurgu", party_id=1, doctor_name="Dr. Uyarı Kurgu", year=2026, month=1, success=False
            )
        )
        db.session.commit()
        refresh_notifications(date(2026, 10, 18))
        refresh_notifications(date(2026, 10, 18))
        rows = list(db.session.scalars(db.select(Notification)))
        assert {n.kind for n in rows} == {"whatsapp", "backup", "rate", "overdue"}
        assert len(rows) == 5 and unread_count(1) == 5
        notification_id = next(n.id for n in rows if n.source_key.startswith("send:"))
    login(client, "admin", "admin-pass")
    assert client.get("/notifications/").status_code == 200
    client.post(f"/notifications/{notification_id}/read")
    with app.app_context():
        assert unread_count(1) == 4 and unread_count(2) == 5
    assert "gönderilemedi" not in client.get("/notifications/?durum=okunmadi").get_data(as_text=True)
    client.post(f"/notifications/{notification_id}/read", data={"unread": "1"})
    with app.app_context():
        assert unread_count(1) == 5
        db.session.add(
            MakbuzSendLog(
                batch_id="kurgu2", party_id=1, doctor_name="Dr. Uyarı Kurgu", year=2026, month=1, success=True
            )
        )
        db.session.commit()
        refresh_notifications()
        assert not db.session.get(Notification, notification_id).is_active
        # Resolve then re-open the same warning: old read status must clear.
        backup_note = db.session.scalar(db.select(Notification).where(Notification.kind == "backup"))
        db.session.add(NotificationRead(notification_id=backup_note.id, user_id=1))
        db.session.commit()
        monkeypatch.setattr(svc, "latest_backup_time", datetime.now)
        refresh_notifications()
        assert not backup_note.is_active
        monkeypatch.setattr(svc, "latest_backup_time", lambda: datetime.now() - timedelta(days=2))
        refresh_notifications()
        assert backup_note.is_active
        assert db.session.get(NotificationRead, (backup_note.id, 1)) is None
    assert client.post("/notifications/refresh").status_code == 302
