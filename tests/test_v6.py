"""V6 regresyon testleri: tahsilat fişi, cari ekstre, nakit akışı, telafi
görevleri ve v5 incelemesinde bulunan hataların düzeltmeleri.

Bütün veriler kurgusaldır (+90 555 aralığı).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import bcrypt
import pytest

from app.extensions import db
from app.models.models import (
    Makbuz,
    MakbuzPayment,
    Party,
    PartyPayment,
    PartyType,
    Receipt,
    Settings,
    User,
)
from app.services.makbuz_account_service import (
    party_balance,
    record_opening_balance_payment,
    record_payment,
    void_receipt,
)
from app.services.party_service import PartyService
from conftest import login


def _doctor(name="Dr. Kurgu Hekim", phone="+90 555 000 10 10", **kwargs) -> int:
    party = Party(party_type=PartyType.DENTIST, name=name, phone=phone, **kwargs)
    db.session.add(party)
    db.session.commit()
    return party.id


def _work(party_id: int, day: date, price: str) -> None:
    PartyService.create_work_order(
        party_id,
        {
            "work_date": day.isoformat(),
            "apparatus_type": "Hawley plağı",
            "patient_name": "Hasta Kurgu",
            "apparatus_price": price,
        },
    )


def _makbuz(party_id: int, year: int, month: int) -> Makbuz:
    return db.session.execute(
        db.select(Makbuz).where(Makbuz.party_id == party_id, Makbuz.year == year, Makbuz.month == month)
    ).scalar_one()


def _set(key: str, value: str) -> None:
    import app as app_module

    row = db.session.execute(db.select(Settings).where(Settings.key == key)).scalar_one_or_none()
    if row is None:
        db.session.add(Settings(key=key, value=value))
    else:
        row.value = value
    db.session.commit()
    app_module.invalidate_settings_cache()


# ---------------------------------------------------------------------------
# Tahsilat fişi
# ---------------------------------------------------------------------------


def test_split_payment_is_one_numbered_receipt_and_voids_as_a_whole(app):
    with app.app_context():
        pid = _doctor(previous_balance=Decimal("500.00"))
        _work(pid, date(2026, 8, 5), "300")
        _work(pid, date(2026, 9, 5), "1000")
        sept = _makbuz(pid, 2026, 9)

        receipt = record_payment(sept, payment_date=date(2026, 9, 30), amount=Decimal("1800"), method="cash")
        db.session.commit()

        assert receipt.receipt_no == "TF-2026-00001"
        assert receipt.amount == Decimal("1800.00")
        assert sorted(e.amount for e in receipt.makbuz_entries) == [Decimal("300.00"), Decimal("1000.00")]
        assert [e.amount for e in receipt.party_entries] == [Decimal("500.00")]
        assert party_balance(db.session.get(Party, pid)) == Decimal("0.00")

        void_receipt(receipt)
        db.session.commit()

        assert db.session.execute(db.select(db.func.count(MakbuzPayment.id))).scalar() == 0
        assert db.session.execute(db.select(db.func.count(PartyPayment.id))).scalar() == 0
        assert db.session.execute(db.select(db.func.count(Receipt.id)).where(Receipt.voided_at.is_(None))).scalar() == 0
        assert receipt.voided_at is not None and receipt.allocations_json
        assert party_balance(db.session.get(Party, pid)) == Decimal("1800.00")
        assert _makbuz(pid, 2026, 9).status == Makbuz.STATUS_DRAFT


def test_receipt_numbers_are_sequential_per_year(app):
    with app.app_context():
        pid = _doctor(previous_balance=Decimal("900.00"))
        party = db.session.get(Party, pid)
        first = record_opening_balance_payment(
            party, payment_date=date(2025, 12, 30), amount=Decimal("100"), method="cash"
        )
        second = record_opening_balance_payment(
            party, payment_date=date(2026, 1, 2), amount=Decimal("100"), method="cash"
        )
        third = record_opening_balance_payment(
            party, payment_date=date(2026, 1, 3), amount=Decimal("100"), method="card"
        )
        db.session.commit()
        assert [first.receipt_no, second.receipt_no, third.receipt_no] == [
            "TF-2025-00001",
            "TF-2026-00001",
            "TF-2026-00002",
        ]
        with pytest.raises(ValueError, match="devreden borcu aşamaz"):
            record_opening_balance_payment(party, payment_date=date(2026, 1, 4), amount=Decimal("601"), method="cash")
        with pytest.raises(ValueError, match="Geçerli"):
            record_opening_balance_payment(party, payment_date=date(2026, 1, 4), amount=Decimal("0"), method="cash")


def test_paid_period_payment_does_not_create_zero_amount_entries(app):
    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 8, 5), "400")
        _work(pid, date(2026, 9, 5), "100")
        sept = _makbuz(pid, 2026, 9)
        record_payment(sept, payment_date=date(2026, 9, 10), amount=Decimal("100"), method="cash")
        db.session.commit()

        # Eylül kapalı; ödeme ağustosa akmalı, eylüle 0 TL satır yazılmamalı.
        receipt = record_payment(sept, payment_date=date(2026, 9, 20), amount=Decimal("400"), method="cash")
        db.session.commit()
        assert [(e.makbuz.month, e.amount) for e in receipt.makbuz_entries] == [(8, Decimal("400.00"))]
        assert all(e.amount > 0 for e in db.session.execute(db.select(MakbuzPayment)).scalars())


def test_receipt_routes_render_print_and_void(app, client):
    with app.app_context():
        pid = _doctor(name="Dr. Fiş Şükrü")
        _work(pid, date(2026, 9, 5), "1000")
        receipt_id = record_payment(
            _makbuz(pid, 2026, 9),
            payment_date=date(2026, 9, 9),
            amount=Decimal("250"),
            method="transfer",
            reference="EFT-9",
        ).id
        db.session.commit()

    login(client, "staff", "staff-pass")
    page = client.get(f"/payments/receipts/{receipt_id}").get_data(as_text=True)
    assert "TF-2026-00001" in page and "Eylül 2026 hesap özeti" in page
    assert "Fişi geri al" not in page  # personel fiş geri alamaz
    pdf = client.get(f"/payments/receipts/{receipt_id}/pdf")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")
    paid_tab = client.get("/payments/?tab=paid").get_data(as_text=True)
    assert "TF-2026-00001" in paid_tab
    client.post(f"/payments/receipts/{receipt_id}/void")
    with app.app_context():
        assert db.session.get(Receipt, receipt_id) is not None

    client.post("/logout")
    login(client, "admin", "admin-pass")
    response = client.post(f"/payments/receipts/{receipt_id}/void", follow_redirects=True)
    assert "bütün parçalarıyla geri alındı" in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Receipt, receipt_id).voided_at is not None


def test_deleting_one_part_of_a_receipt_voids_the_whole_receipt(app, client):
    with app.app_context():
        pid = _doctor(previous_balance=Decimal("200.00"))
        _work(pid, date(2026, 9, 5), "100")
        receipt = record_payment(
            _makbuz(pid, 2026, 9), payment_date=date(2026, 9, 9), amount=Decimal("300"), method="cash"
        )
        db.session.commit()
        part_id = receipt.party_entries[0].id

    login(client, "admin", "admin-pass")
    client.post(f"/payments/party-entries/{part_id}/delete")
    with app.app_context():
        assert db.session.execute(db.select(db.func.count(MakbuzPayment.id))).scalar() == 0
        assert party_balance(db.session.get(Party, pid)) == Decimal("300.00")


def test_unmark_paid_voids_full_receipts_including_parts_on_other_periods(app, client):
    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 8, 5), "200")
        _work(pid, date(2026, 9, 5), "100")
        sept = _makbuz(pid, 2026, 9)
        record_payment(sept, payment_date=date(2026, 9, 9), amount=Decimal("300"), method="cash")
        db.session.commit()
        sept_id = sept.id

    login(client, "admin", "admin-pass")
    response = client.post(f"/payments/{sept_id}/unmark-paid", follow_redirects=True)
    assert "TF-2026-00001" in response.get_data(as_text=True)
    with app.app_context():
        assert _makbuz(pid, 2026, 8).collected_amount == Decimal("0.00")
        assert party_balance(db.session.get(Party, pid)) == Decimal("300.00")


# ---------------------------------------------------------------------------
# v5 incelemesindeki hatalar
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url_template",
    [
        "/makbuzlar/pdf?view=month&year=2026&month=2",
        "/parties/{pid}/summary/pdf?view=month&year=2026&month=8",
        "/parties/{pid}/ledger.pdf?preset=all",
    ],
)
def test_pdf_filenames_are_latin1_safe_for_turkish_months_and_names(app, client, url_template):
    """Gerçek WSGI sunucusu başlıkları latin-1 ile yazar; 'ş', 'ğ', 'ı' bağlantıyı koparıyordu."""
    with app.app_context():
        pid = _doctor(name="Dr. Şükrü Ağaoğlu")
        _work(pid, date(2026, 2, 5), "100")
        _work(pid, date(2026, 8, 5), "100")
    login(client, "admin", "admin-pass")
    response = client.get(url_template.format(pid=pid))
    assert response.status_code == 200
    header = response.headers["Content-Disposition"]
    header.encode("latin-1")  # UnicodeEncodeError fırlatmamalı
    assert "filename*=UTF-8''" in header


def test_kdv_toggle_keeps_paid_periods_and_never_loses_collected_money(app):
    with app.app_context():
        pid = _doctor(applies_kdv=True)
        _work(pid, date(2026, 8, 5), "1000")
        _work(pid, date(2026, 9, 5), "1000")
        aug = _makbuz(pid, 2026, 8)
        assert aug.grand_total == Decimal("1100.00")
        record_payment(aug, payment_date=date(2026, 9, 1), amount=Decimal("1100"), method="cash")
        db.session.commit()

        party = db.session.get(Party, pid)
        PartyService.update_party(pid, {"name": party.name, "phone": party.phone, "is_active": "on"})

        aug, sept = _makbuz(pid, 2026, 8), _makbuz(pid, 2026, 9)
        assert aug.vat_applied is True and aug.grand_total == Decimal("1100.00")
        assert aug.collected_amount == Decimal("1100.00")
        assert sept.vat_applied is False and sept.grand_total == Decimal("1000.00")


def test_regenerating_a_paid_period_keeps_its_saved_vat_and_collection(app, client):
    with app.app_context():
        pid = _doctor(applies_kdv=True)
        _work(pid, date(2026, 8, 5), "1000")
        record_payment(_makbuz(pid, 2026, 8), payment_date=date(2026, 9, 1), amount=Decimal("1100"), method="cash")
        db.session.commit()

    login(client, "admin", "admin-pass")
    client.post(f"/makbuzlar/{pid}/generate", data={"year": 2026, "month": 8}, follow_redirects=True)
    with app.app_context():
        aug = _makbuz(pid, 2026, 8)
        assert aug.vat_applied is True and aug.grand_total == Decimal("1100.00")
        assert aug.collected_amount == Decimal("1100.00")


def test_staff_cannot_delete_monthly_statements(app, client):
    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 9, 5), "100")
        makbuz_id = _makbuz(pid, 2026, 9).id

    login(client, "staff", "staff-pass")
    client.post(f"/makbuzlar/{makbuz_id}/delete")
    client.post("/makbuzlar/bulk-delete", data={"year": 2026, "month": 9, "party_ids": [pid]})
    with app.app_context():
        assert db.session.get(Makbuz, makbuz_id) is not None

    client.post("/logout")
    login(client, "admin", "admin-pass")
    client.post(f"/makbuzlar/{makbuz_id}/delete")
    with app.app_context():
        assert db.session.get(Makbuz, makbuz_id) is None


def test_disabling_portal_logs_dentist_out_instead_of_redirect_loop(app, client):
    with app.app_context():
        _set("portal_enabled", "true")
        pid = _doctor()
        db.session.add(
            User(
                username="hekim",
                password_hash=bcrypt.hashpw(b"hekim-pass-1", bcrypt.gensalt()).decode(),
                full_name="Dr. Kurgu",
                role=User.ROLE_DENTIST,
                party_id=pid,
            )
        )
        db.session.commit()
    login(client, "hekim", "hekim-pass-1")
    with app.app_context():
        _set("portal_enabled", "false")

    first = client.get("/portal/")
    assert first.status_code == 302 and first.headers["Location"].endswith("/login")
    second = client.get("/login")
    assert second.status_code == 200  # oturum kapandı; tekrar portala yönlenmiyor


def test_day_view_shows_only_that_days_doctors_and_real_open_balance(app):
    from app.services.makbuz_service import resolve_makbuzlar_query

    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 9, 1), "1000")
        _work(pid, date(2026, 9, 2), "1000")
        record_payment(_makbuz(pid, 2026, 9), payment_date=date(2026, 9, 3), amount=Decimal("1500"), method="cash")
        db.session.commit()

        quiet_day = resolve_makbuzlar_query({"view": "day", "date": "2026-09-10"})
        assert quiet_day["all_doctors"] == []

        busy_day = resolve_makbuzlar_query({"view": "day", "date": "2026-09-01"})
        row = next(d for d in busy_day["all_doctors"] if d["party_id"] == pid)
        assert row["grand_total"] == Decimal("1000.00")
        assert row["total_due"] == Decimal("500.00")


def test_remaining_kdv_split_never_attributes_kdv_to_carried_debt(app):
    from app.services.makbuz_service import resolve_makbuzlar_query

    with app.app_context():
        pid = _doctor(applies_kdv=True, previous_balance=Decimal("1000.00"))
        _work(pid, date(2026, 9, 5), "1000")
        row = next(
            d
            for d in resolve_makbuzlar_query({"view": "month", "year": "2026", "month": "9"})["all_doctors"]
            if d["party_id"] == pid
        )
        assert row["total_due"] == Decimal("2100.00")
        assert row["kalan_kdv"] == Decimal("100.00")
        assert row["kalan_net"] == Decimal("2000.00")


@pytest.mark.parametrize(
    "url",
    [
        "/makbuzlar/?month=13",
        "/makbuzlar/?month=0&year=abc",
        "/parties/work-orders?view=year&year=0",
        "/parties/{pid}?view=year&year=0",
        "/parties/{pid}?month=99",
        "/parties/{pid}/summary/pdf?view=year&year=99999",
        "/makbuzlar/{pid}?year=1&month=13",
    ],
)
def test_out_of_range_period_parameters_fall_back_instead_of_500(app, client, url):
    with app.app_context():
        pid = _doctor()
    login(client, "admin", "admin-pass")
    assert client.get(url.format(pid=pid)).status_code == 200


def test_mark_paid_get_for_missing_statement_is_404_without_side_effects(app, client):
    login(client, "admin", "admin-pass")
    assert client.get("/payments/999999/mark-paid").status_code == 404


def test_login_form_keeps_next_parameter(client):
    page = client.get("/login?next=/payments/").get_data(as_text=True)
    assert 'action="/login?next=/payments/"' in page


# ---------------------------------------------------------------------------
# Cari ekstre
# ---------------------------------------------------------------------------


def test_ledger_running_balance_matches_account_balance(app):
    from app.services.ledger_service import build_ledger

    with app.app_context():
        pid = _doctor(applies_kdv=True, previous_balance=Decimal("250.00"))
        _work(pid, date(2026, 8, 5), "1000")
        _work(pid, date(2026, 9, 5), "500")
        record_payment(_makbuz(pid, 2026, 9), payment_date=date(2026, 9, 20), amount=Decimal("1400"), method="cash")
        db.session.commit()
        party = db.session.get(Party, pid)

        full = build_ledger(party, date(2000, 1, 1), date(2026, 12, 31))
        assert full.opening_balance == Decimal("250.00")
        assert [line.kind for line in full.lines] == ["work", "vat", "work", "vat", "payment"]
        assert len([line for line in full.lines if line.kind == "payment"]) == 1  # bölünmüş ödeme tek satır
        assert full.closing_balance == party_balance(party) == Decimal("500.00")

        september = build_ledger(party, date(2026, 9, 1), date(2026, 9, 30))
        assert september.opening_balance == Decimal("1350.00")
        assert september.closing_balance == Decimal("500.00")
        assert september.total_debit - september.total_credit == Decimal("-850.00")


def test_ledger_mid_month_range_includes_this_months_kdv_after_void_and_repay(app):
    """Bir ay içinde biten aralık (ör. "Bu yıl" = bugüne kadar) KDV'yi de içermeli.

    KDV ay sonuna yazıldığında, geri alınıp yeniden girilen tam tahsilat ekstrede
    görünüp KDV görünmüyordu ve doktor KDV kadar alacaklı çıkıyordu.
    """
    from app.services.ledger_service import build_ledger

    with app.app_context():
        pid = _doctor(applies_kdv=True)
        _work(pid, date(2026, 10, 18), "2800")
        makbuz = _makbuz(pid, 2026, 10)
        assert makbuz.grand_total == Decimal("3080.00")

        first = record_payment(makbuz, payment_date=date(2026, 10, 18), amount=Decimal("3080"), method="cash")
        db.session.commit()
        void_receipt(first)
        db.session.commit()
        record_payment(_makbuz(pid, 2026, 10), payment_date=date(2026, 10, 18), amount=Decimal("3080"), method="cash")
        db.session.commit()

        party = db.session.get(Party, pid)
        assert party_balance(party) == Decimal("0.00")
        this_year = build_ledger(party, date(2026, 1, 1), date(2026, 10, 18))
        assert [line.kind for line in this_year.lines] == ["work", "vat", "payment"]
        assert this_year.total_debit == Decimal("3080.00")
        assert this_year.closing_balance == Decimal("0.00")


def test_ledger_range_presets(app):
    from app.services.ledger_service import resolve_range

    today = date(2026, 2, 14)
    assert resolve_range("month", None, None, today)[:2] == (date(2026, 2, 1), today)
    assert resolve_range("quarter", None, None, today)[:2] == (date(2025, 12, 1), today)
    assert resolve_range("all", None, None, today)[0] == date(2000, 1, 1)
    assert resolve_range("bogus", None, None, today)[:2] == (date(2026, 1, 1), today)
    assert resolve_range(None, date(2026, 1, 5), date(2026, 1, 9), today) == (
        date(2026, 1, 5),
        date(2026, 1, 9),
        "custom",
    )
    assert resolve_range(None, date(2026, 1, 9), date(2026, 1, 5), today)[2] == "year"


def test_ledger_pages_pdf_and_whatsapp_send(app, client, monkeypatch):
    from app.services.whatsapp_service import WhatsAppService

    with app.app_context():
        pid = _doctor(name="Dr. Ekstre Çağla")
        no_phone = _doctor(name="Dr. Telefonsuz", phone=None)
        _work(pid, date(2026, 9, 5), "700")

    sent = {}

    def fake_send(phone, data, filename, caption=""):
        sent.update(phone=phone, data=data, filename=filename, caption=caption)
        return {"success": True, "message": "ok"}

    monkeypatch.setattr(WhatsAppService, "send_document", classmethod(lambda cls, *a, **k: fake_send(*a, **k)))
    login(client, "staff", "staff-pass")
    html = client.get(f"/parties/{pid}/ledger?preset=all").get_data(as_text=True)
    assert "Cari ekstre" in html and "Hasta Kurgu" in html
    assert client.get(f"/parties/{pid}/ledger.pdf?start=2026-09-01&end=2026-09-30").data.startswith(b"%PDF")

    response = client.post(f"/parties/{pid}/ledger/send?preset=all", follow_redirects=True)
    assert "WhatsApp ile gönderildi" in response.get_data(as_text=True)
    assert sent["data"].startswith(b"%PDF")
    assert "resmi fatura değildir" in sent["caption"]
    sent["filename"].encode("ascii")

    response = client.post(f"/parties/{no_phone}/ledger/send", follow_redirects=True)
    assert "telefon numarası kayıtlı değil" in response.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Nakit akışı
# ---------------------------------------------------------------------------


def test_cashflow_uses_default_rates_without_history_and_forecasts(app):
    from app.services.cashflow_service import DEFAULT_RATES, build_cashflow

    with app.app_context():
        pid = _doctor(previous_balance=Decimal("1000.00"))
        _work(pid, date(2026, 9, 10), "2000")
        _work(pid, date(2026, 6, 10), "500")
        record_payment(_makbuz(pid, 2026, 9), payment_date=date(2026, 10, 2), amount=Decimal("400"), method="cash")
        db.session.commit()

        cf = build_cashflow(date(2026, 10, 17))
        assert cf.rates_from_history is False
        assert cf.this_month == Decimal("400.00")
        assert cf.months[-1].collected == Decimal("400.00") and len(cf.months) == 12
        by_label = {b.label: b for b in cf.buckets}
        assert by_label["0–30 gün"].outstanding == Decimal("1600.00")
        assert by_label["90+ gün"].outstanding == Decimal("500.00")
        assert cf.opening_debt.outstanding == Decimal("1000.00")
        assert cf.open_total == Decimal("3100.00")
        expected = (
            Decimal("1600.00") * DEFAULT_RATES[0]
            + Decimal("500.00") * DEFAULT_RATES[3]
            + Decimal("1000.00") * DEFAULT_RATES[3]
        )
        assert cf.expected_30 == expected.quantize(Decimal("0.01"))
        assert cf.debtors[0].balance == Decimal("3100.00")


def test_cashflow_rates_come_from_history_when_enough_closed_periods(app):
    from app.services.cashflow_service import build_cashflow

    with app.app_context():
        pid = _doctor()
        for month in range(1, 7):
            _work(pid, date(2026, month, 3), "2000")
            m = _makbuz(pid, 2026, month)
            end = date(2026, month, 28)
            record_payment(m, payment_date=end + timedelta(days=10), amount=Decimal("1000"), method="cash")
            record_payment(m, payment_date=end + timedelta(days=40), amount=Decimal("500"), method="cash")
            record_payment(m, payment_date=end + timedelta(days=70), amount=Decimal("250"), method="cash")
            record_payment(m, payment_date=end + timedelta(days=100), amount=Decimal("25"), method="cash")
            db.session.commit()

        cf = build_cashflow(date(2026, 12, 31))
        assert cf.rates_from_history is True
        rates = [b.rate for b in cf.buckets]
        assert rates[0] == Decimal("0.50") and rates[1] == Decimal("0.50") and rates[2] == Decimal("0.50")
        assert rates[3] == Decimal("0.10")


def test_cashflow_page_and_target_permissions(app, client):
    login(client, "staff", "staff-pass")
    assert "Nakit akışı" in client.get("/reports/cashflow").get_data(as_text=True)
    client.post("/reports/cashflow/target", data={"target": "50000"})
    with app.app_context():
        from app.services.cashflow_service import get_target

        assert get_target() is None

    client.post("/logout")
    login(client, "admin", "admin-pass")
    client.post("/reports/cashflow/target", data={"target": "50000"})
    with app.app_context():
        from app.services.cashflow_service import get_target

        assert get_target() == Decimal("50000.00")
    assert (
        "geçerli"
        in client.post("/reports/cashflow/target", data={"target": "-5"}, follow_redirects=True)
        .get_data(as_text=True)
        .lower()
    )
    client.post("/reports/cashflow/target", data={"target": ""})
    with app.app_context():
        from app.services.cashflow_service import get_target

        assert get_target() is None


def test_dashboard_shows_v6_agenda(app, client):
    with app.app_context():
        pid = _doctor()
        _work(pid, date.today().replace(day=1), "100")
    login(client, "admin", "admin-pass")
    html = client.get("/").get_data(as_text=True)
    assert "30 günde beklenen" in html
    assert "Son tahsilat fişleri" in html
    assert "wa-connect-banner" in html


# ---------------------------------------------------------------------------
# Telafi görevleri ve yedek kopyası
# ---------------------------------------------------------------------------


def test_catch_up_takes_missed_backup_and_respects_auto_send_window(app, monkeypatch):
    import app.services.backup_service as backup
    import app.services.scheduler_service as sched

    calls = []
    monkeypatch.setattr(backup, "latest_backup_time", lambda: datetime.now() - timedelta(hours=40))
    monkeypatch.setattr(backup, "create_backup", lambda: calls.append("backup"))
    monkeypatch.setattr(sched, "_generate_monthly_drafts", lambda app: calls.append("drafts"))
    monkeypatch.setattr(sched, "_auto_send_monthly_makbuzlar", lambda app: calls.append("send"))
    monkeypatch.setattr(sched, "_send_payment_reminders", lambda app: calls.append("remind"))
    sched._catch_up(app)
    assert {"drafts", "send", "backup"} <= set(calls)

    calls.clear()
    monkeypatch.setattr(backup, "latest_backup_time", lambda: datetime.now() - timedelta(hours=1))
    sched._catch_up(app)
    assert "backup" not in calls


def test_auto_send_skips_after_window(app, monkeypatch):
    import app.services.scheduler_service as sched

    class Late(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 9)

    monkeypatch.setattr(sched, "date", Late)
    monkeypatch.setattr(sched, "auto_send_enabled", lambda: pytest.fail("pencere dışında ayar okunmamalı"))
    sched._auto_send_monthly_makbuzlar(app)


def test_scheduler_can_be_disabled_by_config(app):
    import app.services.scheduler_service as sched

    app.testing = False
    app.config["SCHEDULER_ENABLED"] = False
    try:
        sched.init_scheduler(app)
        assert sched._scheduler is None
    finally:
        app.testing = True


def test_backup_is_mirrored_and_missing_mirror_is_skipped(app, tmp_path):
    import sqlite3

    from app.services.backup_service import MIRROR_SETTING_KEY, mirror_backup

    source = tmp_path / "makroortodonti_20261017_021500.db"
    conn = sqlite3.connect(source)
    conn.execute("create table t (x int)")
    conn.commit()
    conn.close()

    with app.app_context():
        assert mirror_backup(source) is None  # ayar yok

        missing = tmp_path / "takili-olmayan-disk"
        _set(MIRROR_SETTING_KEY, str(missing))
        assert mirror_backup(source) is None
        assert not missing.exists()  # yerel klasör açılmadı

        mirror = tmp_path / "icloud"
        mirror.mkdir()
        _set(MIRROR_SETTING_KEY, str(mirror))
        copied = mirror_backup(source)
        assert copied == mirror / source.name and copied.exists()


def test_settings_reject_missing_mirror_folder(app, client, tmp_path):
    login(client, "admin", "admin-pass")
    response = client.post("/settings/update", data={"backup_mirror_dir": str(tmp_path / "yok")}, follow_redirects=True)
    assert "bulunamadı" in response.get_data(as_text=True)
    client.post("/settings/update", data={"backup_mirror_dir": str(tmp_path)})
    with app.app_context():
        value = db.session.execute(db.select(Settings.value).where(Settings.key == "backup_mirror_dir")).scalar()
        assert value == str(tmp_path)


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------


def test_http_filename_helpers():
    from app.services.http_utils import ascii_filename, content_disposition

    assert ascii_filename("özet Şubat ığdır.pdf") == "ozet_Subat_igdir.pdf"
    assert ascii_filename("???") == "dosya"
    header = content_disposition("Ağustos.pdf", download=True)
    assert header.startswith('attachment; filename="Agustos.pdf"')
    header.encode("latin-1")


def test_work_order_item_names_handle_json_and_plain_text(app):
    from app.models.models import WorkOrder

    wo = WorkOrder(apparatus_type='[{"name": "Twin-block", "price": 10}, "Retainer", ""]', extra_addons="Vida, Yay")
    assert wo.apparatus_names == ["Twin-block", "Retainer"]
    assert wo.extra_names == ["Vida", "Yay"]
    assert WorkOrder(apparatus_type="", extra_addons=None).apparatus_names == []


# ---------------------------------------------------------------------------
# Migration: eski tahsilatların fişe dönüştürülmesi
# ---------------------------------------------------------------------------


def test_receipts_migration_groups_v5_split_payments_and_keeps_every_row(tmp_path):
    import sqlite3

    from flask_migrate import upgrade

    from app import create_app

    db_path = tmp_path / "legacy.db"

    class MigrationConfig:
        TESTING = True
        SECRET_KEY = "test-secret"
        ENCRYPTION_KEY = "test-encryption-key-longer-than-thirty-two"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        WTF_CSRF_ENABLED = False

    migration_app = create_app(MigrationConfig)
    with migration_app.app_context():
        upgrade(revision="20261017_02")

    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        INSERT INTO parties (id, party_type, name, phone, notification_channel, is_active, previous_balance, applies_kdv,
                             created_at, updated_at)
        VALUES (1, 'dentist', 'Dr. Göç Testi', '+90 555 000 77 77', 'whatsapp', 1, 500, 0, '2026-01-01', '2026-01-01');
        INSERT INTO makbuzlar (id, party_id, year, month, work_order_count, subtotal, vat_applied, vat_rate, vat_amount,
                               grand_total, status, generated_at, created_at, updated_at)
        VALUES (1, 1, 2026, 8, 1, 300, 0, 0, 0, 300, 'paid', '2026-09-01', '2026-09-01', '2026-09-01'),
               (2, 1, 2026, 9, 1, 1000, 0, 0, 0, 1000, 'paid', '2026-10-01', '2026-10-01', '2026-10-01');
        -- v5 tek ödemesi (1.800 TL) üç satıra bölünmüş
        INSERT INTO makbuz_payments (id, makbuz_id, payment_date, amount, method, notes, created_at, updated_at) VALUES
            (1, 2, '2026-10-05', 1000, 'cash', NULL, '2026-10-05 10:00:00', '2026-10-05 10:00:00'),
            (2, 1, '2026-10-05', 300, 'cash', 'Aktarılan tahsilat (2026-09)', '2026-10-05 10:00:01', '2026-10-05 10:00:01');
        INSERT INTO party_payments (id, party_id, payment_date, amount, method, notes, created_at, updated_at) VALUES
            (1, 1, '2026-10-05', 500, 'cash', 'Devreden borç tahsilatı (2026-09)', '2026-10-05 10:00:01',
             '2026-10-05 10:00:01'),
            (2, 1, '2026-03-01', 40, 'card', 'Eski ayrı ödeme', '2026-03-01 09:00:00', '2026-03-01 09:00:00');
        """
    )
    conn.commit()
    conn.close()

    with migration_app.app_context():
        upgrade()
        receipts = db.session.execute(db.select(Receipt).order_by(Receipt.receipt_no)).scalars().all()
        assert [(r.receipt_no, r.amount) for r in receipts] == [
            ("TF-2026-00001", Decimal("40.00")),
            ("TF-2026-00002", Decimal("1800.00")),
        ]
        assert db.session.execute(db.select(db.func.count(MakbuzPayment.id))).scalar() == 2
        assert db.session.execute(db.select(db.func.count(PartyPayment.id))).scalar() == 2
        assert (
            db.session.execute(
                db.select(db.func.count(MakbuzPayment.id)).where(MakbuzPayment.receipt_id.is_(None))
            ).scalar()
            == 0
        )
        db.session.remove()
        db.engine.dispose()


# ---------------------------------------------------------------------------
# PDF kalem dökümü: aparey ve ekstra tek listede
# ---------------------------------------------------------------------------


def _wo(**kwargs):
    from app.models.models import WorkOrder

    base = dict(party_id=1, work_date=date(2026, 9, 1), patient_name="Hasta", extra_addons=None, is_remake=False)
    base.update(kwargs)
    base.setdefault("total_price", base.get("apparatus_price", 0) + base.get("extra_price", 0))
    return WorkOrder(**base)


def test_line_items_merge_apparatus_and_extras_with_try_amounts(app):
    import json

    from app.services.work_order_items import line_items

    wo = _wo(
        apparatus_type=json.dumps(
            [
                {"name": "Bi Helix", "price": 1200, "currency": "TL"},
                {"name": "Activator (FKO)", "price": 2500, "currency": "TL"},
            ]
        ),
        extra_addons=json.dumps(
            [
                {"name": "3 way (Bertoni)", "price": 25, "currency": "EUR"},
                {"name": "Ekstra Vida", "price": 4.5, "currency": "EUR"},
            ]
        ),
        apparatus_price=Decimal("3700.00"),
        extra_price=Decimal("1638.73"),  # 29,50 € × 55,55 = 1.638,725 → kayıtta 1.638,73
        exchange_rate_applied=Decimal("55.5500"),
    )
    with app.app_context():
        lines = line_items(wo)
    assert [(line.name, line.amount) for line in lines] == [
        ("Bi Helix", Decimal("1200.00")),
        ("Activator (FKO)", Decimal("2500.00")),
        ("3 way (Bertoni)", Decimal("1388.75")),
        ("Ekstra Vida", Decimal("249.98")),  # kuruş farkı son kaleme eklendi
    ]
    assert sum(line.amount for line in lines) == wo.total_price
    assert not any(line.is_adjustment for line in lines)


def test_line_items_show_manual_price_change_as_adjustment(app):
    import json

    from app.services.work_order_items import line_items

    wo = _wo(
        apparatus_type=json.dumps([{"name": "Hawley", "price": 1000, "currency": "TL"}]), apparatus_price=Decimal("900")
    )
    with app.app_context():
        lines = line_items(wo)
    assert [(line.name, line.amount, line.is_adjustment) for line in lines] == [
        ("Hawley", Decimal("1000.00"), False),
        ("Fiyat düzeltmesi", Decimal("-100.00"), True),
    ]


def test_line_items_plain_text_remake_and_usd(app):
    import json

    from app.models.models import ExchangeRate
    from app.services.work_order_items import line_items

    plain = _wo(
        apparatus_type="Hawley Plak, Monoblok",
        extra_addons="Vida",
        apparatus_price=Decimal("500"),
        extra_price=Decimal("50"),
    )
    remake = _wo(
        apparatus_type=json.dumps([{"name": "Twin-block", "price": 3000, "currency": "TL"}]),
        apparatus_price=Decimal("0"),
        is_remake=True,
    )
    mixed = _wo(
        apparatus_type=json.dumps([{"name": "Retainer", "price": 10, "currency": "EUR"}]),
        extra_addons=json.dumps([{"name": "Yay", "price": 2, "currency": "USD"}]),
        apparatus_price=Decimal("400.00"),
        extra_price=Decimal("70.00"),
        exchange_rate_applied=Decimal("40.0000"),
        work_date=date(2026, 9, 1),
    )
    with app.app_context():
        db.session.add(
            ExchangeRate(rate_date=date(2026, 9, 1), eur_to_try=Decimal("40"), usd_to_try=Decimal("35"), source="ecb")
        )
        db.session.commit()
        assert [(line.name, line.amount) for line in line_items(plain)] == [
            ("Hawley Plak, Monoblok", Decimal("500.00")),
            ("Vida", Decimal("50.00")),
        ]
        assert [(line.name, line.amount) for line in line_items(remake)] == [("Twin-block", Decimal("0.00"))]
        assert [(line.name, line.amount) for line in line_items(mixed)] == [
            ("Retainer", Decimal("400.00")),
            ("Yay", Decimal("70.00")),  # USD kuru o günün kayıtlı kurundan (2 × 35)
        ]


def test_statement_pdf_lists_items_without_separate_extra_column(app):
    import json

    from app.services.makbuz_pdf_service import generate_makbuz_pdf

    with app.app_context():
        pid = _doctor(name="Dr. Kalem Kurgu")
        PartyService.create_work_order(
            pid,
            {
                "work_date": "2026-09-05",
                "patient_name": "Hasta Kalem",
                "apparatus_type": json.dumps([{"name": "Bi Helix", "price": 1200, "currency": "TL"}]),
                "extra_addons": json.dumps([{"name": "Ekstra Vida", "price": 300, "currency": "TL"}]),
                "apparatus_price": "1200",
                "extra_price": "300",
            },
        )
        makbuz = _makbuz(pid, 2026, 9)
        pdf = generate_makbuz_pdf(makbuz, makbuz_work_orders := [*makbuz.party.work_orders])
        assert pdf.startswith(b"%PDF") and makbuz_work_orders


def test_line_items_label_priced_extras_without_names(app):
    from app.services.work_order_items import line_items

    wo = _wo(apparatus_type="Retainer", extra_addons=None, apparatus_price=Decimal("1800"), extra_price=Decimal("350"))
    with app.app_context():
        assert [(line.name, line.amount) for line in line_items(wo)] == [
            ("Retainer", Decimal("1800.00")),
            ("Diğer işlem", Decimal("350.00")),
        ]
