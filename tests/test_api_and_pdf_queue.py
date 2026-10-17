"""PDF kuyruğu ve API endpoint testleri."""

from __future__ import annotations

from decimal import Decimal


from app.extensions import db
from app.models.models import Party, PartyType
from conftest import login


def _make_dentist(app, name="Dr. API Test", phone="+905550001234"):
    with app.app_context():
        party = Party(party_type=PartyType.DENTIST, name=name, phone=phone, is_active=True)
        db.session.add(party)
        db.session.commit()
        return party.id


# ---------------------------------------------------------------------------
# PDF Queue tests
# ---------------------------------------------------------------------------


class TestPdfQueue:
    def test_submit_and_complete(self):
        from app.services.pdf_queue import PdfQueue

        def _success():
            return b"%PDF-fake"

        job_id = PdfQueue.submit(_success)
        import time

        time.sleep(0.3)

        job = PdfQueue.get_result(job_id)
        assert job is not None
        assert job.status == "completed"
        assert job.result == b"%PDF-fake"

    def test_submit_and_fail(self):
        from app.services.pdf_queue import PdfQueue

        def _fail():
            raise RuntimeError("boom")

        job_id = PdfQueue.submit(_fail)
        import time

        time.sleep(0.3)

        job = PdfQueue.get_result(job_id)
        assert job is not None
        assert job.status == "failed"
        assert "boom" in job.error

    def test_get_nonexistent_job(self):
        from app.services.pdf_queue import PdfQueue

        assert PdfQueue.get_result("nonexistent") is None

    def test_worker_thread_has_app_context(self, app):
        """Regression test: the worker thread must push app.app_context()
        like every other background service (whatsapp_service,
        makbuz_send_queue), otherwise any submitted job that touches the DB
        or current_app raises "working outside of application context"."""
        from app.services.pdf_queue import PdfQueue
        from flask import current_app

        def _needs_app_context():
            # Raises RuntimeError outside an app context.
            return current_app.name

        job_id = PdfQueue.submit(_needs_app_context)
        import time

        time.sleep(0.3)

        job = PdfQueue.get_result(job_id)
        assert job is not None
        assert job.status == "completed", job.error
        assert job.result == app.name


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------


def test_json_safe_preserves_decimal_precision():
    from app.routes.api import _json_safe

    assert _json_safe(Decimal("12345678901234567890.12")) == "12345678901234567890.12"


class TestApiParties:
    def test_list_parties(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/parties")
        assert res.status_code == 200
        data = res.get_json()
        assert isinstance(data, list)
        assert len(data) > 0
        assert "name" in data[0]
        assert "party_type" in data[0]

    def test_get_party(self, client, app):
        login(client, "admin", "admin-pass")
        party_id = _make_dentist(app, name="Dr. API Detail")
        res = client.get(f"/api/v1/parties/{party_id}")
        assert res.status_code == 200
        data = res.get_json()
        assert data["party"]["name"] == "Dr. API Detail"
        assert "work_orders" in data
        assert "makbuz" in data

    def test_get_party_not_found(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/parties/999999")
        assert res.status_code == 404


class TestApiWorkOrders:
    def test_list_work_orders(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/work-orders")
        assert res.status_code == 200
        data = res.get_json()
        assert "work_orders" in data
        assert "period" in data
        assert "total" in data


class TestApiMakbuzlar:
    def test_list_makbuzlar(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/makbuzlar")
        assert res.status_code == 200
        data = res.get_json()
        assert "makbuzlar" in data

    def test_get_makbuz_not_found(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/makbuzlar/999999")
        assert res.status_code == 404


class TestApiTreatments:
    def test_list_treatments(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/treatments")
        assert res.status_code == 200
        data = res.get_json()
        assert isinstance(data, list)
        assert len(data) > 0
        assert "name" in data[0]
        assert "category" in data[0]

    def test_list_treatments_by_category(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/treatments?category=ana_islemler")
        assert res.status_code == 200
        data = res.get_json()
        for t in data:
            assert t["category"] == "ana_islemler"


class TestApiExchangeRate:
    def test_get_exchange_rate(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/exchange-rate")
        assert res.status_code == 200
        data = res.get_json()
        assert "eur_to_try" in data
        assert data["eur_to_try"] == "40.0000"


class TestApiDashboard:
    def test_dashboard_summary(self, client, app):
        login(client, "admin", "admin-pass")
        res = client.get("/api/v1/dashboard")
        assert res.status_code == 200
        data = res.get_json()
        assert "active_dentists" in data
        assert "monthly_work_orders" in data
        assert data["monthly_total_try"] == "0.00"
        assert data["eur_to_try"] == "40.0000"


class TestInternalJsonSessionAuth:
    def test_no_session_returns_401_json(self, client):
        res = client.get("/api/v1/parties")
        assert res.status_code == 401
        assert res.get_json() == {"error": "unauthorized"}

    def test_old_bearer_token_does_not_grant_access(self, client, app):
        import hashlib
        from app.models.models import User

        raw_token = "old-test-token"
        with app.app_context():
            user = db.session.scalar(db.select(User).where(User.username == "admin"))
            user.api_token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
            db.session.commit()
        assert client.get("/api/v1/parties", headers={"Authorization": f"Bearer {raw_token}"}).status_code == 401

    def test_staff_session_can_use_internal_search(self, client):
        login(client, "staff", "staff-pass")
        assert client.get("/api/v1/parties").status_code == 200

    def test_external_api_token_management_removed(self, client):
        login(client, "admin", "admin-pass")
        assert client.post("/settings/api-token/generate").status_code == 404
        assert client.post("/settings/api-token/revoke").status_code == 404
        html = client.get("/settings/").get_data(as_text=True)
        assert "Token Oluştur" not in html
        assert "API erişimi" not in html
