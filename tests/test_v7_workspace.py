from datetime import date
from decimal import Decimal
from io import BytesIO

import re
from openpyxl import load_workbook

from app.extensions import db
from app.models.models import Party, PartyType
from app.services.party_service import PartyService
from conftest import login


def test_workspace_tabs_sorting_and_selected_exports(app, client):
    with app.app_context():
        for name, amount in (("Dr. Zümrüt Kurgu", "150"), ("Dr. Ada Kurgu", "300")):
            party = Party(name=name, party_type=PartyType.DENTIST, previous_balance=Decimal(amount))
            db.session.add(party)
            db.session.commit()
            PartyService.create_work_order(
                party.id,
                {
                    "work_date": date.today().isoformat(),
                    "patient_name": "Kurgu Liste",
                    "apparatus_type": "Hawley",
                    "apparatus_price": amount,
                },
            )
    login(client, "admin", "admin-pass")
    for tab in ("ozet", "isler", "ekstre", "odemeler", "bilgiler", "unknown"):
        html = client.get(f"/parties/1?sekme={tab}").get_data(as_text=True)
        assert 'class="doctor-tabs"' in html and "doctor-account-card" in html
        assert 'aria-current="page"' in html
    for path, table in (
        ("/parties/?sirala=-bakiye", "doctors"),
        ("/parties/work-orders?sirala=-tutar", "orders"),
        ("/makbuzlar/?sirala=-tutar", "statements"),
    ):
        html = client.get(path).get_data(as_text=True)
        assert f'data-table="{table}"' in html and "data-select-all" in html
        body = html.split(f'data-table="{table}"', 1)[1].split("<tbody>", 1)[1].split("</tbody>", 1)[0]
        names = re.findall(r"<tr>(.*?)</tr>", body, re.S)
        assert "Ada" in names[0] and "Zümrüt" in names[1]
        assert 'aria-sort="descending"' in html
        assert "Sütunlar" in html and "Sırala" in html
    for path in (
        "/parties/?sirala=telefon",
        "/parties/?sirala=aylik",
        "/parties/?sirala=-odenen",
        "/parties/?sirala=nonsense",
        "/parties/work-orders?sirala=hasta",
        "/makbuzlar/?sirala=doktor",
    ):
        assert client.get(path).status_code == 200
    for path, selected in (("/parties/selected.xlsx", "2"), ("/parties/work-orders/selected.xlsx", "1")):
        assert client.post(path, data={}).status_code == 302
        response = client.post(path, data={"selected": [selected]})
        assert response.status_code == 200
        workbook = load_workbook(BytesIO(response.data))
        rows = list(workbook.active.values)
        assert len(rows) == 3 and "resmi fatura değildir" in rows[-1][0]
        workbook.close()


def test_dashboard_periods_and_shared_table_disabled_for_year(app, client):
    with app.app_context():
        PartyService.create_work_order(
            1,
            {
                "work_date": date.today().isoformat(),
                "patient_name": "Kurgu Dönem",
                "apparatus_type": "Hawley",
                "apparatus_price": "120",
            },
        )
    login(client, "admin", "admin-pass")
    for period, title in (("bu-ay", "Bu ay"), ("gecen-ay", "Geçen ay"), ("yil", "Bu yıl"), ("wrong", "Bu ay")):
        html = client.get(f"/?donem={period}").get_data(as_text=True)
        assert "Bugün yapılacaklar" in html and title + " iş tutarı" in html
    html = client.get("/makbuzlar/?view=year").get_data(as_text=True)
    assert "disabled" in re.search(r'<input[^>]*id="select-all-parties"[^>]*>', html)[0]
    assert all("disabled" in box for box in re.findall(r"<input[^>]*data-row-select[^>]*>", html))
