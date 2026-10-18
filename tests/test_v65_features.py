"""v6.5: Türkçe tutar biçimi, toplu tahsilat/silme, filtreler, gösterge şeridi, zaman çizelgesi."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.extensions import db
from app.models.models import Makbuz, MakbuzSendLog, Party, PartyType, Receipt
from app.services.formatting import format_number, format_tl
from app.services.makbuz_account_service import party_balance, record_payment
from app.services.party_service import PartyService
from conftest import login


def _doctor(name="Dr. Yedi Kurgu", phone="+90 555 000 30 30", **kwargs) -> int:
    party = Party(party_type=PartyType.DENTIST, name=name, phone=phone, **kwargs)
    db.session.add(party)
    db.session.commit()
    return party.id


def _work(party_id: int, day: date, price: str, patient="Hasta Kurgu") -> None:
    PartyService.create_work_order(
        party_id,
        {
            "work_date": day.isoformat(),
            "apparatus_type": "Hawley plağı",
            "patient_name": patient,
            "apparatus_price": price,
        },
    )


def _makbuz(party_id: int, year: int, month: int) -> Makbuz:
    return db.session.execute(
        db.select(Makbuz).where(Makbuz.party_id == party_id, Makbuz.year == year, Makbuz.month == month)
    ).scalar_one()


def test_turkish_number_format():
    assert format_number(1234.5) == "1.234,50"
    assert format_number(Decimal("1234567.891"), 2) == "1.234.567,89"
    assert format_number("abc") == "0,00"
    assert format_number(None) == "0,00"
    assert format_number(2.5, 4) == "2,5000"
    assert format_tl(Decimal("-280")) == "-₺280,00"
    assert format_tl(0) == "₺0,00"
    assert format_tl(1500, 0) == "₺1.500"


def test_jinja_helpers(app):
    with app.app_context():
        env = app.jinja_env
        assert env.filters["tl"](Decimal("12.5")) == "₺12,50"
        assert env.globals["pct_change"](150, 100) == 50
        assert env.globals["pct_change"](50, 0) is None
        assert env.globals["pct_change"]("x", 1) is None
        pid = _doctor(applies_kdv=True)
        _work(pid, date(2026, 9, 1), "1000")
        wo = db.session.get(Party, pid).work_orders[0]
        assert env.globals["wo_vat"](wo) == Decimal("100.00")


def test_bulk_collect_and_delete_pending(app, client):
    with app.app_context():
        a = _doctor(name="Dr. Toplu Bir")
        b = _doctor(name="Dr. Toplu İki", phone="+90 555 000 30 31", previous_balance=Decimal("250.00"))
        c = _doctor(name="Dr. Toplu Üç", phone="+90 555 000 30 32")
        _work(a, date(2026, 9, 5), "400")
        _work(c, date(2026, 9, 5), "300")
        _work(c, date(2026, 8, 5), "200")
        record_payment(_makbuz(c, 2026, 8), payment_date=date(2026, 8, 20), amount=Decimal("50"), method="cash")
        db.session.commit()
        ma, mc_sep, mc_aug = _makbuz(a, 2026, 9).id, _makbuz(c, 2026, 9).id, _makbuz(c, 2026, 8).id
        db.session.add(
            MakbuzSendLog(batch_id="z", makbuz_id=mc_sep, party_id=c, doctor_name="Dr. Toplu Üç", year=2026, month=9)
        )
        db.session.commit()

    login(client, "staff", "staff-pass")
    html = client.get("/payments/").get_data(as_text=True)
    assert 'id="bulk-pending-form"' in html and f'value="m:{ma}"' in html and f'value="o:{b}"' in html
    assert "Özetleri sil" not in html  # yalnız yönetici

    assert "en az bir satır" in client.post("/payments/pending/bulk", data={}, follow_redirects=True).get_data(
        as_text=True
    )
    assert "Geçersiz işlem" in client.post(
        "/payments/pending/bulk", data={"selected": [f"m:{ma}"], "action": "x"}, follow_redirects=True
    ).get_data(as_text=True)
    assert "yöntemi" in client.post(
        "/payments/pending/bulk",
        data={"selected": [f"m:{ma}"], "action": "collect", "payment_method": "gold"},
        follow_redirects=True,
    ).get_data(as_text=True)
    assert "yetkiniz yok" in client.post(
        "/payments/pending/bulk", data={"selected": [f"m:{ma}"], "action": "delete"}, follow_redirects=True
    ).get_data(as_text=True)

    done = client.post(
        "/payments/pending/bulk",
        data={
            "selected": [f"m:{ma}", f"o:{b}", "m:abc"],
            "action": "collect",
            "payment_method": "transfer",
            "paid_at": "2026-10-01",
        },
        follow_redirects=True,
    ).get_data(as_text=True)
    assert "2 fişle toplam ₺650,00 tahsil edildi" in done
    with app.app_context():
        assert party_balance(db.session.get(Party, a)) == Decimal("0.00")
        assert party_balance(db.session.get(Party, b)) == Decimal("0.00")
        assert db.session.execute(db.select(db.func.count(Receipt.id))).scalar() == 3

    again = client.post(
        "/payments/pending/bulk", data={"selected": [f"m:{ma}"], "action": "collect"}, follow_redirects=True
    ).get_data(as_text=True)
    assert "tutar kalmamış" in again

    client.post("/logout")
    login(client, "admin", "admin-pass")
    deleted = client.post(
        "/payments/pending/bulk",
        data={"selected": [f"m:{mc_sep}", f"m:{mc_aug}", f"o:{b}"], "action": "delete"},
        follow_redirects=True,
    ).get_data(as_text=True)
    assert "1 aylık hesap özeti silindi" in deleted
    assert "Devreden borç satırları silinmez" in deleted and "Ödemesi olduğu için atlananlar" in deleted
    with app.app_context():
        assert db.session.get(Makbuz, mc_sep) is None and db.session.get(Makbuz, mc_aug) is not None
        assert db.session.execute(db.select(MakbuzSendLog)).scalar_one().makbuz_id is None


def test_doctor_filters_pagination_and_cards(app, client):
    with app.app_context():
        debtor = _doctor(name="Dr. Borçlu Kurgu")
        _doctor(name="Dr. Borçsuz Kurgu", phone="+90 555 000 30 33")
        _work(debtor, date(2026, 9, 5), "100")
        for index in range(30):
            db.session.add(Party(party_type=PartyType.DENTIST, name=f"Dr. Sayfa {index:02d}", phone=None))
        db.session.commit()
    login(client, "admin", "admin-pass")
    filtered = client.get("/parties/?status=active&borclu=1").get_data(as_text=True)
    assert "Dr. Borçlu Kurgu" in filtered and "Dr. Borçsuz Kurgu" not in filtered
    assert 'name="borclu" value="1"' in filtered

    page_one = client.get("/parties/?status=active").get_data(as_text=True)
    assert 'class="page-number is-current" aria-current="page">1<' in page_one
    assert "Sayfa 2" in page_one and "Sonraki" in page_one
    assert "party-card-tags" in page_one and "party-card-collect disabled" in page_one


def test_statement_status_chips_and_work_pill(app, client):
    with app.app_context():
        pid = _doctor()
        _work(pid, date.today(), "100")
    login(client, "admin", "admin-pass")
    html = client.get("/makbuzlar/").get_data(as_text=True)
    assert 'class="status-chip is-draft' in html and "status-chip__count" in html
    assert 'class="count-pill"' in html and "stat-cell" in html
    assert "toolbar-panel period-toolbar" in html


def test_dashboard_insights_tooltip_and_dates(app, client):
    with app.app_context():
        pid = _doctor(applies_kdv=True)
        PartyService.create_work_order(
            pid,
            {
                "work_date": date.today().isoformat(),
                "apparatus_type": '[{"id": 1, "name": "Plak", "price": 100, "currency": "TL"}, {"id": 2, "name": "Vida", "price": 50, "currency": "TL"}]',
                "patient_name": "İpucu Hasta",
                "apparatus_price": "150",
            },
        )
    login(client, "admin", "admin-pass")
    html = client.get("/").get_data(as_text=True)
    assert 'class="insight-grid"' in html and "heatmap__day" in html and "mini-bar is-current" in html
    assert html.index('class="overview-grid"') < html.index('class="insight-grid"')
    assert 'data-tip="Plak · ₺100,00' in html and "+1 işlem" in html
    assert "+ KDV ₺15,00" in html and "₺165,00" in html
    assert "stat-trend" in html or "stat-icon" in html


def test_doctor_timeline_lists_work_payments_and_sends(app, client):
    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 9, 5), "400", patient="Çizelge Hasta")
        record_payment(_makbuz(pid, 2026, 9), payment_date=date(2026, 9, 6), amount=Decimal("100"), method="cash")
        db.session.add_all(
            [
                MakbuzSendLog(batch_id="t", party_id=pid, doctor_name="x", year=2026, month=9, success=True),
                MakbuzSendLog(batch_id="t", party_id=pid, doctor_name="x", year=2026, month=9, success=False),
            ]
        )
        db.session.commit()
    login(client, "admin", "admin-pass")
    html = client.get(f"/parties/{pid}").get_data(as_text=True)
    assert "Son hareketler" in html and "Çizelge Hasta" in html and "Ödeme alındı" in html
    assert "WhatsApp ile gönderildi" in html and "gönderilemedi" in html
    assert "Son hareketler" not in client.get(f"/parties/{pid}?search=xyz").get_data(as_text=True)

    with app.app_context():
        empty = _doctor(name="Dr. Boş Kurgu", phone="+90 555 000 30 34")
    assert "Henüz hareket yok" in client.get(f"/parties/{empty}").get_data(as_text=True)


def test_receipt_summary_explains_remaining_debt(app, client):
    from app.routes.payments import METHOD_LABELS, _receipt_allocations
    from app.services.document_pdf_service import generate_receipt_pdf

    with app.app_context():
        pid = _doctor(applies_kdv=True)
        _work(pid, date(2026, 9, 5), "1000")
        partial = record_payment(
            _makbuz(pid, 2026, 9), payment_date=date(2026, 9, 6), amount=Decimal("600"), method="cash"
        )
        db.session.commit()
        partial_id = partial.id
        rest = record_payment(
            _makbuz(pid, 2026, 9), payment_date=date(2026, 9, 7), amount=Decimal("500"), method="cash"
        )
        db.session.commit()
        assert generate_receipt_pdf(rest, _receipt_allocations(rest), METHOD_LABELS).startswith(b"%PDF")
        rest_id = rest.id
    login(client, "admin", "admin-pass")
    html = client.get(f"/payments/receipts/{partial_id}").get_data(as_text=True)
    assert "Bu ödemeyle Eylül 2026 hesabından ₺600,00 düşüldü" in html and "receipt-summary" in html
    assert "Bu ay için borç kalmadı" in client.get(f"/payments/receipts/{rest_id}").get_data(as_text=True)


def test_catalogue_inline_save_controls(app, client):
    login(client, "admin", "admin-pass")
    html = client.get("/treatments/").get_data(as_text=True)
    assert 'class="save-row" disabled' in html and "catalog-save-all" in html


def test_asset_version_changes_with_files(app, client):
    login(client, "admin", "admin-pass")
    html = client.get("/").get_data(as_text=True)
    from app import __version__

    assert f"css/v6.css?v={__version__}." in html and f"js/app.js?v={__version__}." in html
