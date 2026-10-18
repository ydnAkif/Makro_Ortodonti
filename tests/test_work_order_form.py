"""Work order form: refill after errors, doctor picker and "save and add another"."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.extensions import db
from app.models.models import Party, PartyType, WorkOrder
from conftest import login


def _make_doctor(app, name="Dr. Form Test", phone="+905559990031", active=True):
    with app.app_context():
        party = Party(party_type=PartyType.DENTIST, name=name, phone=phone, is_active=active)
        db.session.add(party)
        db.session.commit()
        return party.id


def _count(app, party_id):
    with app.app_context():
        return db.session.execute(db.select(db.func.count(WorkOrder.id)).where(WorkOrder.party_id == party_id)).scalar()


def test_rejected_add_keeps_typed_values(client, app):
    login(client, "admin", "admin-pass")
    party_id = _make_doctor(app)

    response = client.post(
        f"/parties/{party_id}/work-orders/add",
        data={
            "work_date": "2026-06-15",
            "patient_name": "Deniz Korunur",
            "apparatus_type": "Nance",
            "apparatus_price": "-1",
            "notes": "Acil teslim",
            "is_remake": "on",
        },
    )
    assert response.status_code == 422
    html = response.get_data(as_text=True)
    assert "negatif olamaz" in html
    assert 'value="Deniz Korunur"' in html
    assert 'value="2026-06-15"' in html
    assert "Acil teslim</textarea>" in html
    assert 'id="is_remake" name="is_remake" checked' in html
    assert _count(app, party_id) == 0


def test_rejected_edit_keeps_typed_values(client, app):
    login(client, "admin", "admin-pass")
    party_id = _make_doctor(app)
    with app.app_context():
        wo = WorkOrder(
            party_id=party_id,
            work_date=date(2026, 6, 10),
            apparatus_type="Nance",
            patient_name="Eski Ad",
            apparatus_price=Decimal("100.00"),
            extra_price=Decimal("0.00"),
            total_price=Decimal("100.00"),
        )
        db.session.add(wo)
        db.session.commit()
        wo_id = wo.id

    response = client.post(
        f"/parties/{party_id}/work-orders/{wo_id}/edit",
        data={"work_date": "2026-06-10", "patient_name": "Yeni Ad", "apparatus_price": "-5"},
    )
    assert response.status_code == 422
    assert 'value="Yeni Ad"' in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(WorkOrder, wo_id).patient_name == "Eski Ad"


def test_new_form_lists_active_doctors_and_preselects(client, app):
    login(client, "admin", "admin-pass")
    party_id = _make_doctor(app, name="Dr. Aktif Hekim")
    _make_doctor(app, name="Dr. Pasif Hekim", phone="+905559990032", active=False)

    html = client.get("/parties/work-orders/new").get_data(as_text=True)
    assert 'id="party-search"' in html
    assert "Dr. Aktif Hekim" in html
    assert "Dr. Pasif Hekim" not in html.rsplit("</header>", 1)[-1]

    html = client.get(f"/parties/work-orders/new?party_id={party_id}&work_date=2026-05-03").get_data(as_text=True)
    assert f'name="party_id" value="{party_id}"' in html
    assert 'value="2026-05-03"' in html


def test_new_form_requires_doctor(client, app):
    login(client, "admin", "admin-pass")
    inactive_id = _make_doctor(app, active=False)

    for party_id in ("", str(inactive_id)):
        response = client.post(
            "/parties/work-orders/new",
            data={"party_id": party_id, "work_date": "2026-06-15", "patient_name": "Seçimsiz Hasta"},
        )
        assert response.status_code == 422
        html = response.get_data(as_text=True)
        assert "bir doktor seçin" in html
        assert 'value="Seçimsiz Hasta"' in html
    assert _count(app, inactive_id) == 0


def test_new_form_creates_for_chosen_doctor(client, app):
    login(client, "admin", "admin-pass")
    party_id = _make_doctor(app)

    response = client.post(
        "/parties/work-orders/new",
        data={
            "party_id": party_id,
            "work_date": "2026-06-15",
            "patient_name": "Formdan Hasta",
            "apparatus_type": "Nance",
            "apparatus_price": "250.00",
        },
    )
    assert response.status_code == 302
    assert f"/parties/{party_id}?" in response.headers["Location"]
    assert _count(app, party_id) == 1


def test_save_and_new_returns_to_blank_form_for_same_doctor(client, app):
    login(client, "admin", "admin-pass")
    party_id = _make_doctor(app)

    response = client.post(
        f"/parties/{party_id}/work-orders/add",
        data={
            "work_date": "2026-06-15",
            "patient_name": "Seri Hasta",
            "apparatus_type": "Nance",
            "apparatus_price": "250.00",
            "after_save": "new",
            "return_to": "work_orders",
            "return_view": "day",
        },
    )
    assert response.status_code == 302
    location = response.headers["Location"]
    assert "/parties/work-orders/new" in location
    assert f"party_id={party_id}" in location
    assert "work_date=2026-06-15" in location
    assert "return_to=work_orders" in location
    assert _count(app, party_id) == 1

    html = client.get(location).get_data(as_text=True)
    assert "Seri Hasta iş emri eklendi" in html
    assert 'name="patient_name" value=""' in html
    assert 'name="return_to" value="work_orders"' in html


def test_edit_form_has_no_doctor_picker_or_save_and_new(client, app):
    login(client, "admin", "admin-pass")
    party_id = _make_doctor(app)
    with app.app_context():
        wo = WorkOrder(
            party_id=party_id,
            work_date=date(2026, 6, 10),
            apparatus_type="Nance",
            patient_name="Düzenlenen",
            apparatus_price=Decimal("100.00"),
            extra_price=Decimal("0.00"),
            total_price=Decimal("100.00"),
        )
        db.session.add(wo)
        db.session.commit()
        wo_id = wo.id

    html = client.get(f"/parties/{party_id}/work-orders/{wo_id}/edit").get_data(as_text=True)
    assert 'id="party-search"' not in html
    assert "data-submit-new" not in html
