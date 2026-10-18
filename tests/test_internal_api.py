"""Arayüzün tek JSON uç noktası: ⌘K araması (oturum gerektirir)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.extensions import db
from app.models.models import Party, PartyType, WorkOrder
from conftest import login


def test_search_without_session_returns_401_json(client):
    response = client.get("/api/v1/search?q=dr")
    assert response.status_code == 401
    assert response.get_json() == {"error": "unauthorized"}


def test_bearer_header_never_grants_access(client):
    response = client.get("/api/v1/search?q=dr", headers={"Authorization": "Bearer herhangi-bir-token"})
    assert response.status_code == 401


def test_staff_session_finds_doctors_and_patients(client, app):
    with app.app_context():
        party = Party(party_type=PartyType.DENTIST, name="Dr. Çağrı Kurgu", phone="+90 555 000 12 12")
        db.session.add(party)
        db.session.flush()
        db.session.add(
            WorkOrder(
                party_id=party.id,
                work_date=date(2026, 9, 1),
                patient_name="Şule Hasta",
                apparatus_type="Hawley",
                apparatus_price=Decimal("10"),
                extra_price=Decimal("0"),
                total_price=Decimal("10"),
            )
        )
        db.session.commit()

    login(client, "staff", "staff-pass")
    assert client.get("/api/v1/search").get_json() == {"items": []}
    items = client.get("/api/v1/search?q=cagri").get_json()["items"]
    assert [item["type"] for item in items] == ["Eylem", "Eylem", "Eylem", "Doktor"]
    assert items[0]["url"].startswith("/payments/collect?party_id=")
    commands = client.get("/api/v1/search?q=tahsilat cagri").get_json()["items"]
    assert [item["type"] for item in commands] == ["Eylem"] and "Tahsilat al" in commands[0]["name"]
    assert client.get("/api/v1/search?q=ekstre").get_json() == {"items": []}
    items = client.get("/api/v1/search?q=sule").get_json()["items"]
    assert items[0]["type"] == "İş Emri" and "Şule Hasta" in items[0]["name"]


@pytest.mark.parametrize(
    "path",
    ["/api/v1/parties", "/api/v1/work-orders", "/api/v1/makbuzlar", "/api/v1/dashboard", "/api/v1/treatments"],
)
def test_removed_json_endpoints_are_gone(client, path):
    login(client, "admin", "admin-pass")
    assert client.get(path).status_code == 404


def test_external_api_token_management_removed(client):
    login(client, "admin", "admin-pass")
    assert client.post("/settings/api-token/generate").status_code == 404
    html = client.get("/settings/").get_data(as_text=True)
    assert "Token Oluştur" not in html
