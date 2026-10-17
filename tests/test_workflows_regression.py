"""Regressions for account exports, delivery, recovery and administration.

All records and backups are isolated fixtures. External SMTP is replaced at
its transport boundary so no messages leave the test process.
"""

from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import MagicMock

import pytest
from openpyxl import load_workbook

from app import invalidate_settings_cache
from app.extensions import db
from app.models.models import Makbuz, Party, PartyType, Settings, User, WorkOrder
from app.services.makbuz_service import generate_makbuz
from conftest import login


@pytest.fixture
def account(app):
    with app.app_context():
        party = Party(name="Dr. Örnek Hesap", party_type=PartyType.DENTIST, email="ornek@example.com", applies_kdv=True)
        db.session.add(party)
        db.session.flush()
        db.session.add(
            WorkOrder(
                party_id=party.id,
                work_date=date(2026, 6, 12),
                patient_name="Örnek Hasta",
                apparatus_type='[{"name":"Hawley","price":50,"currency":"EUR"}, "Plak"]',
                extra_addons="Zemberek",
                apparatus_price=Decimal("1000"),
                extra_price=Decimal("100"),
                total_price=Decimal("1100"),
            )
        )
        db.session.flush()
        summary = generate_makbuz(party.id, 2026, 6, vat_applied=True, vat_rate=Decimal("10"))
        db.session.commit()
        return party.id, summary.id


def test_pdf_and_excel_exports_preserve_account_amounts(client, app, account):
    pid, mid = account
    login(client, "admin", "admin-pass")
    for url in [
        "/parties/work-orders/pdf?view=all",
        f"/parties/{pid}/summary/pdf?year=2026&month=6",
        f"/parties/{pid}/summary/pdf?view=year&year=2026",
        f"/parties/{pid}/summary/pdf?month=13",
        "/makbuzlar/pdf?year=2026&month=6",
    ]:
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.data.startswith(b"%PDF-")
        assert response.mimetype == "application/pdf"
    for url, expected in [
        ("/parties/work-orders/export.xlsx?view=all", 1100),
        ("/makbuzlar/export.xlsx?year=2026&month=6", 1210),
    ]:
        response = client.get(url)
        assert response.status_code == 200
        workbook = load_workbook(BytesIO(response.data))
        rows = list(workbook.active.values)
        assert any(expected in row for row in rows[1:])
        assert any("Hawley" in str(value) for row in rows for value in row) if "work-orders" in url else len(rows) == 2
        workbook.close()


def test_smtp_delivery_attaches_real_pdf_and_handles_failures(client, app, account, monkeypatch):
    from app.services.email_service import send_makbuz_email
    from app.services.security_service import encrypt_value

    pid, mid = account
    transport = MagicMock()
    smtp = MagicMock(return_value=transport)
    monkeypatch.setattr("app.services.email_service.smtplib.SMTP", smtp)
    with app.app_context():
        db.session.execute(
            db.update(Settings).where(Settings.key == "smtp_password").values(value=encrypt_value("test-mail-pass"))
        )
        db.session.commit()
        ok, _ = send_makbuz_email(mid)
        assert ok
        message = transport.__enter__.return_value.send_message.call_args.args[0]
        assert message["To"] == "ornek@example.com"
        attachment = next(message.iter_attachments())
        assert attachment.get_content_type() == "application/pdf"
        assert attachment.get_payload(decode=True).startswith(b"%PDF-")
        transport.__enter__.return_value.starttls.assert_called_once()
        db.session.execute(db.update(Settings).where(Settings.key == "smtp_port").values(value="invalid"))
        db.session.commit()
        assert send_makbuz_email(mid)[0]
        smtp.assert_called_with("smtp.gmail.com", 587, timeout=15)
        smtp.side_effect = OSError("SMTP unavailable")
        assert not send_makbuz_email(mid)[0]
        db.session.execute(db.update(Settings).where(Settings.key == "smtp_password").values(value=""))
        db.session.commit()
        assert "yapılandırılmamış" in send_makbuz_email(mid)[1]
        db.session.get(Party, pid).email = ""
        db.session.commit()
        assert "e-posta adresi" in send_makbuz_email(mid)[1]
        assert not send_makbuz_email(999999)[0]
    login(client, "admin", "admin-pass")
    response = client.post(f"/makbuzlar/{mid}/send-email", follow_redirects=True)
    assert response.status_code == 200


def test_settings_user_creation_and_password_validation(client, app):
    login(client, "admin", "admin-pass")
    for data, text in [
        ({}, "zorunludur"),
        ({"username": "new", "password": "short"}, "en az 8"),
        ({"username": "admin", "password": "valid-password"}, "zaten kayıtlı"),
    ]:
        assert text in client.post("/settings/users/add", data=data, follow_redirects=True).get_data(as_text=True)
    response = client.post(
        "/settings/users/add",
        data={"username": "new", "password": "valid-password", "role": "unknown"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        user = db.session.scalar(db.select(User).where(User.username == "new"))
        assert user.role == "staff"
        uid = user.id
    assert client.post(f"/settings/users/{uid}/toggle-active").status_code == 302
    with app.app_context():
        assert not db.session.get(User, uid).is_active
    assert "Kendi hesabınızı" in client.post("/settings/users/1/toggle-active", follow_redirects=True).get_data(
        as_text=True
    )
    for data, text in [
        ({}, "zorunludur"),
        ({"current_password": "wrong", "new_password": "valid-password"}, "hatalı"),
        ({"current_password": "admin-pass", "new_password": "short"}, "en az 8"),
        (
            {"current_password": "admin-pass", "new_password": "valid-password", "confirm_password": "different"},
            "eşleşmiyor",
        ),
    ]:
        assert text in client.post("/settings/change-password", data=data, follow_redirects=True).get_data(as_text=True)
    assert (
        client.post(
            "/settings/change-password",
            data={
                "current_password": "admin-pass",
                "new_password": "changed-password",
                "confirm_password": "changed-password",
            },
        ).status_code
        == 302
    )
    client.post("/logout")
    assert "Genel bakış" in login(client, "admin", "changed-password").get_data(as_text=True)


def test_backup_restore_round_trip_and_cli_validation(client, app, tmp_path, monkeypatch):
    from app.services import backup_service as backups

    monkeypatch.setattr(backups, "_data_dir", lambda: tmp_path)
    with app.app_context():
        backup = backups.create_backup()
        user = db.session.get(User, 1)
        user.full_name = "Changed after backup"
        db.session.commit()
        assert backups.restore_backup(backup.name).exists()
        assert db.session.get(User, 1).full_name == "Admin User"
        assert backups.get_backup_path("../invalid.db") is None
        assert backups.list_backups()[0]["filename"] == backup.name
        invalid = tmp_path / "invalid.db"
        invalid.write_text("not a database")
        with pytest.raises(ValueError):
            backups.restore_backup(invalid)
        with pytest.raises(FileNotFoundError):
            backups.restore_backup(tmp_path / "missing.db")
    login(client, "admin", "admin-pass")
    assert client.post("/settings/backup/restore/missing.db").status_code == 302
    assert client.post(f"/settings/backup/restore/{backup.name}").status_code == 302
    backups.scheduled_backup(app)
    runner = app.test_cli_runner()
    assert runner.invoke(args=["db-tools", "restore", str(backup)]).exit_code == 0
    assert runner.invoke(args=["db-tools", "restore", str(invalid)]).exit_code == 1
    assert (
        runner.invoke(
            args=["db-tools", "reset-password", "--username", "missing", "--password", "new-password"]
        ).exit_code
        == 0
    )
    assert runner.invoke(args=["db-tools", "reset-password", "--password", "new-password"]).exit_code == 0
    assert (
        runner.invoke(
            args=["db-tools", "create-user", "--username", "cli-user", "--password", "new-password"]
        ).exit_code
        == 0
    )
    assert (
        runner.invoke(
            args=["db-tools", "create-user", "--username", "cli-user", "--password", "new-password"]
        ).exit_code
        == 1
    )
    assert (
        runner.invoke(args=["db-tools", "create-user", "--username", " ", "--password", "new-password"]).exit_code == 1
    )


def test_portal_pdf_access_and_disabled_portal(client, app, account):
    pid, mid = account
    invalidate_settings_cache()
    login(client, "admin", "admin-pass")
    assert client.get("/portal/").status_code == 302
    client.post("/settings/update", data={"portal_enabled": "true"})
    assert client.get(f"/portal/?party_id={pid}&year=2026&month=6").status_code == 200
    assert client.get("/portal/").status_code == 200
    assert client.get(f"/portal/makbuz/{mid}/pdf?download=1").data.startswith(b"%PDF-")
    client.post(
        f"/parties/{pid}/portal-account", data={"portal_username": "example-dentist", "portal_password": "dentist-pass"}
    )
    client.post("/logout")
    login(client, "example-dentist", "dentist-pass")
    assert client.get(f"/portal/makbuz/{mid}/pdf").status_code == 200
    with app.app_context():
        other = Party(name="Dr. Other", party_type=PartyType.DENTIST)
        db.session.add(other)
        db.session.flush()
        m = Makbuz(party_id=other.id, year=2026, month=5)
        db.session.add(m)
        db.session.commit()
        other_mid = m.id
    assert client.get(f"/portal/makbuz/{other_mid}/pdf").status_code == 302
    with app.app_context():
        db.session.get(Party, pid).is_active = False
        db.session.commit()
    assert client.get("/portal/").status_code == 403
    invalidate_settings_cache()


def test_privacy_html_redirects_and_audit_filters(client, app):
    login(client, "admin", "admin-pass")
    with app.app_context():
        party = Party(
            name="Örnek Kişi",
            party_type=PartyType.DENTIST,
            phone="5551112233",
            tax_id="123",
            email="bad-email",
            billing_title="Örnek Ünvan",
            address="Örnek Adres",
        )
        db.session.add(party)
        db.session.commit()
        pid = party.id
    response = client.post(f"/privacy/parties/{pid}/anonymize")
    assert response.status_code == 302
    assert response.location.endswith(f"/parties/{pid}")
    with app.app_context():
        assert not db.session.get(Party, pid).is_active
        assert "*" in db.session.get(Party, pid).name
    assert client.get("/privacy/audit?action=update&entity_type=Party&actor=admin").status_code == 200


def test_pdf_job_api_produces_downloadable_account(client, app, account):
    from app.services.pdf_queue import PdfQueue

    pid, mid = account
    login(client, "admin", "admin-pass")
    response = client.get(f"/api/v1/makbuzlar/{mid}")
    assert response.status_code == 200
    assert response.json["makbuz"]["grand_total"] == "1210.00"
    assert client.get("/api/v1/makbuzlar/999999").status_code == 404
    assert client.post("/api/v1/makbuzlar/999999/pdf-job").status_code == 404
    response = client.post(f"/api/v1/makbuzlar/{mid}/pdf-job")
    assert response.status_code == 202
    jid = response.json["job_id"]
    PdfQueue._worker_thread.join(timeout=10)
    assert client.get(f"/api/v1/pdf-jobs/{jid}").json["ready"]
    download = client.get(f"/api/v1/pdf-jobs/{jid}?download=1")
    assert download.data.startswith(b"%PDF-")
    assert client.get("/api/v1/pdf-jobs/missing").status_code == 404


def test_paginated_work_orders_keep_total_and_navigation(client, app, account):
    pid, _ = account
    with app.app_context():
        for i in range(51):
            db.session.add(
                WorkOrder(
                    party_id=pid,
                    work_date=date(2026, 6, 13),
                    patient_name=f"Sayfa Hasta {i:02d}",
                    apparatus_type="Plak",
                    apparatus_price=Decimal("100"),
                    extra_price=0,
                    total_price=Decimal("100"),
                )
            )
        db.session.commit()
    login(client, "admin", "admin-pass")
    first = client.get("/parties/work-orders?view=month&year=2026&month=6").get_data(as_text=True)
    assert "₺6,200.00" in first
    assert "Sonraki" in first
    second = client.get("/parties/work-orders?view=month&year=2026&month=6&page=2").get_data(as_text=True)
    assert "Sayfa Hasta 00" in second
    assert "Sayfa Hasta 50" not in second
    assert "₺6,200.00" in second
    assert "Önceki" in second


def test_statement_pagination_uses_full_period_totals(client, app, account):
    with app.app_context():
        for i in range(12):
            party = Party(name=f"Dr. Sayfa {i:02d}", party_type=PartyType.DENTIST)
            db.session.add(party)
            db.session.flush()
            db.session.add(
                WorkOrder(
                    party_id=party.id,
                    work_date=date(2026, 6, 12),
                    patient_name="Örnek",
                    apparatus_type="Plak",
                    apparatus_price=Decimal("100"),
                    extra_price=0,
                    total_price=Decimal("100"),
                )
            )
        db.session.commit()
    login(client, "admin", "admin-pass")
    for page in (1, 2):
        html = client.get(f"/makbuzlar/?view=month&year=2026&month=6&per_page=10&page={page}").get_data(as_text=True)
        assert "₺2,410.00" in html
        assert "13 doktor" in html
        assert "Liste sayfaları" in html
    assert "page=1" in html


def test_audit_retention_cli_keeps_recent_events(app):
    from datetime import datetime, timedelta, timezone
    from app.models.models import AuditLog, LoginAttempt

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with app.app_context():
        for age in (0, 4000):
            db.session.add(
                AuditLog(occurred_at=now - timedelta(days=age), action="update", entity_type="RetentionTest")
            )
        for age in (0, 10):
            db.session.add(
                LoginAttempt(
                    username="example",
                    ip_address="127.0.0.1",
                    is_successful=False,
                    created_at=now - timedelta(days=age),
                )
            )
        db.session.commit()
    runner = app.test_cli_runner()
    assert runner.invoke(args=["purge-expired-audit-logs"]).exit_code == 0
    assert runner.invoke(args=["purge-old-login-logs"]).exit_code == 0
    with app.app_context():
        assert (
            db.session.scalar(db.select(db.func.count(AuditLog.id)).where(AuditLog.entity_type == "RetentionTest")) == 1
        )
        assert db.session.scalar(db.select(db.func.count(LoginAttempt.id))) == 1


def test_financial_privacy_block_and_empty_invoice_export(client, app, account):
    login(client, "admin", "admin-pass")
    pid, _ = account
    response = client.post(f"/privacy/parties/{pid}/anonymize", follow_redirects=True)
    assert response.status_code == 200
    assert "Finansal kayıtları" in response.get_data(as_text=True)
    response = client.get("/makbuzlar/fatura-listesi.xlsx?year=2020&month=1")
    workbook = load_workbook(BytesIO(response.data))
    assert len(list(workbook.active.values)) == 1
    workbook.close()


def test_doctor_pagination_is_rendered_once_in_both_views(client, app):
    with app.app_context():
        for i in range(26):
            db.session.add(Party(name=f"Dr. Sayfa {i:02d}", party_type=PartyType.DENTIST))
        db.session.commit()
    login(client, "admin", "admin-pass")
    for url in ("/parties/", "/parties/?partial=1", "/parties/?page=2"):
        html = client.get(url).get_data(as_text=True)
        assert html.count('aria-label="Liste sayfaları"') == 1
        assert 'id="partiesGridView"' in html
        assert 'id="partiesTableView"' in html
        assert "pagination justify-content-center" not in html


def test_unsent_statement_has_collection_action(client, app, account):
    pid, mid = account
    login(client, "admin", "admin-pass")
    with app.app_context():
        assert db.session.get(Makbuz, mid).status == Makbuz.STATUS_DRAFT
    html = client.get(f"/makbuzlar/{pid}?year=2026&month=6").get_data(as_text=True)
    assert f"/payments/{mid}/mark-paid" in html
    response = client.post(f"/payments/{mid}/mark-paid", data={"paid_amount": "200", "payment_method": "cash"})
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Makbuz, mid).outstanding_amount == Decimal("1010.00")
