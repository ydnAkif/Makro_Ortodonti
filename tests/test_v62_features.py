"""v6.2: tahsilat ekranı, ödeme fişi dökümü, ay kapanışı, geçiş aktarımı, geri al."""

from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal

from app.extensions import db
from app.models.models import Makbuz, MakbuzSendLog, Party, PartyType, Receipt, WorkOrder
from app.services.makbuz_account_service import (
    allocate,
    party_balance,
    party_open_accounts,
    record_opening_balance_payment,
    record_party_payment,
    record_payment,
)
from app.services.party_service import PartyService
from conftest import login


def _doctor(name="Dr. Kurgu Tahsil", phone="+90 555 000 20 20", **kwargs) -> int:
    party = Party(party_type=PartyType.DENTIST, name=name, phone=phone, **kwargs)
    db.session.add(party)
    db.session.commit()
    return party.id


def _work(party_id: int, day: date, price: str, patient="Hasta Kurgu", apparatus="Hawley plağı") -> None:
    PartyService.create_work_order(
        party_id,
        {"work_date": day.isoformat(), "apparatus_type": apparatus, "patient_name": patient, "apparatus_price": price},
    )


def _makbuz(party_id: int, year: int, month: int) -> Makbuz:
    return db.session.execute(
        db.select(Makbuz).where(Makbuz.party_id == party_id, Makbuz.year == year, Makbuz.month == month)
    ).scalar_one()


def _fake_whatsapp(monkeypatch, sent: dict, success=True):
    from app.services.whatsapp_service import WhatsAppService

    def fake_send(phone, data, filename, caption=""):
        sent.update(phone=phone, data=data, filename=filename, caption=caption)
        return {"success": success, "message": "ok" if success else "Bağlantı yok"}

    monkeypatch.setattr(WhatsAppService, "send_document", classmethod(lambda cls, *a, **k: fake_send(*a, **k)))


# ---------------------------------------------------------------------------
# Doktor bazında tahsilat
# ---------------------------------------------------------------------------


def test_open_accounts_and_allocation_follow_payment_order(app):
    with app.app_context():
        pid = _doctor(previous_balance=Decimal("300.00"))
        _work(pid, date(2026, 7, 5), "1000")
        _work(pid, date(2026, 9, 5), "500")
        party = db.session.get(Party, pid)

        accounts = party_open_accounts(party)
        # Önce en eski borç: açılış borcu, sonra en eski ay, en son içinde bulunulan ay.
        assert [a["label"] for a in accounts] == ["Devreden (açılış) borcu", "Temmuz 2026", "Eylül 2026"]
        plan = allocate(accounts, Decimal("1200"))
        assert [(p["label"], p["amount"], p["closes"]) for p in plan] == [
            ("Devreden (açılış) borcu", Decimal("300.00"), True),
            ("Temmuz 2026", Decimal("900.00"), False),
        ]

        receipt = record_party_payment(party, payment_date=date(2026, 10, 1), amount=Decimal("1650"), method="cash")
        db.session.commit()
        assert receipt.amount == Decimal("1650.00")
        assert party_balance(party) == Decimal("150.00")
        assert party_open_accounts(party) == [{"label": "Eylül 2026", "outstanding": Decimal("150.00")}]
        assert party.previous_balance_outstanding == Decimal("0.00")


def test_party_payment_without_statements_goes_to_opening_debt(app):
    with app.app_context():
        pid = _doctor(previous_balance=Decimal("800.00"))
        party = db.session.get(Party, pid)
        record_party_payment(party, payment_date=date(2026, 10, 1), amount=Decimal("300"), method="transfer")
        db.session.commit()
        assert party.previous_balance_outstanding == Decimal("500.00")


def test_collect_page_flow(app, client):
    with app.app_context():
        pid = _doctor(applies_kdv=True)
        clear_id = _doctor(name="Dr. Borçsuz Kurgu", phone="+90 555 000 20 21")
        _work(pid, date(2026, 9, 5), "1000")
    login(client, "staff", "staff-pass")

    picker = client.get("/payments/collect").get_data(as_text=True)
    assert 'id="collect-party"' in picker and "Borcu yok" in picker

    page = client.get(f"/payments/collect?party_id={pid}").get_data(as_text=True)
    assert "Bu tahsilat şöyle dağıtılacak" in page and "₺1.100,00" in page
    assert "Borcu olmayan" not in page

    assert "Açık bakiye yok" in client.get(f"/payments/collect?party_id={clear_id}").get_data(as_text=True)

    bad = client.post("/payments/collect", data={"party_id": pid, "paid_amount": "0"})
    assert bad.status_code == 422
    assert client.post("/payments/collect", data={"paid_amount": "10"}).status_code == 422
    bad_method = client.post("/payments/collect", data={"party_id": pid, "paid_amount": "10", "payment_method": "gold"})
    assert bad_method.status_code == 422
    too_much = client.post("/payments/collect", data={"party_id": pid, "paid_amount": "5000", "payment_method": "cash"})
    assert too_much.status_code == 422 and "aşamaz" in too_much.get_data(as_text=True)
    nothing = client.post(
        "/payments/collect", data={"party_id": clear_id, "paid_amount": "10", "payment_method": "cash"}
    )
    assert nothing.status_code == 422

    partial = client.post(
        "/payments/collect",
        data={"party_id": pid, "paid_amount": "600", "payment_method": "cash", "paid_at": "2026-10-02"},
    )
    assert partial.status_code == 302 and "yeni=1" in partial.headers["Location"]
    receipt_page = client.get(partial.headers["Location"]).get_data(as_text=True)
    assert "Kalan bakiye: ₺500,00" in receipt_page
    assert 'data-celebrate="payment"' in receipt_page and "receipt-stamp is-new" in receipt_page

    full = client.post("/payments/collect", data={"party_id": pid, "paid_amount": "500", "payment_method": "card"})
    html = client.get(full.headers["Location"]).get_data(as_text=True)
    assert "Hesap kapandı" in html and "Doktorun açık borcu kalmadı" in html
    with app.app_context():
        assert party_balance(db.session.get(Party, pid)) == Decimal("0.00")


def test_receipt_page_and_pdf_list_work_and_vat(app, client):
    with app.app_context():
        pid = _doctor(applies_kdv=True, previous_balance=Decimal("200.00"))
        _work(pid, date(2026, 9, 5), "1000", patient="Deniz Kurgu", apparatus="Bite plate")
        party = db.session.get(Party, pid)
        receipt = record_party_payment(party, payment_date=date(2026, 9, 20), amount=Decimal("1300"), method="cash")
        db.session.commit()
        receipt_id = receipt.id
    login(client, "admin", "admin-pass")
    html = client.get(f"/payments/receipts/{receipt_id}").get_data(as_text=True)
    assert "Eylül 2026 hesap özeti" in html and "Deniz Kurgu" in html and "Bite plate" in html
    assert "KDV (%10)" in html and "₺100,00" in html and "Bu ödemeyle düşülen" in html
    assert "Ödeme fişi" in html and "Tahsil edilen" not in html
    assert "receipt-stamp is-new" not in html

    pdf = client.get(f"/payments/receipts/{receipt_id}/pdf")
    assert pdf.data.startswith(b"%PDF")
    assert "odeme_fisi_" in pdf.headers["Content-Disposition"]


def test_receipt_pdf_handles_period_without_work_orders(app):
    from app.routes.payments import METHOD_LABELS, _receipt_allocations
    from app.services.document_pdf_service import generate_receipt_pdf

    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 9, 5), "400")
        receipt = record_payment(
            _makbuz(pid, 2026, 9), payment_date=date(2026, 9, 6), amount=Decimal("400"), method="cash"
        )
        db.session.commit()
        db.session.execute(db.delete(WorkOrder).where(WorkOrder.party_id == pid))
        db.session.commit()
        allocations = _receipt_allocations(receipt)
        assert allocations[0]["period"]["orders"] == []
        assert generate_receipt_pdf(receipt, allocations, METHOD_LABELS).startswith(b"%PDF")


def test_send_receipt_over_whatsapp(app, client, monkeypatch):
    with app.app_context():
        pid = _doctor()
        no_phone = _doctor(name="Dr. Telefonsuz Kurgu", phone=None, previous_balance=Decimal("50.00"))
        _work(pid, date(2026, 9, 5), "400")
        paid = record_payment(
            _makbuz(pid, 2026, 9), payment_date=date(2026, 9, 6), amount=Decimal("400"), method="cash"
        )
        other = record_opening_balance_payment(
            db.session.get(Party, no_phone), payment_date=date(2026, 9, 6), amount=Decimal("20"), method="cash"
        )
        db.session.commit()
        paid_id, other_id = paid.id, other.id
    sent: dict = {}
    _fake_whatsapp(monkeypatch, sent)
    login(client, "staff", "staff-pass")
    response = client.post(f"/payments/receipts/{paid_id}/send", follow_redirects=True)
    assert "Ödeme fişi WhatsApp ile gönderildi" in response.get_data(as_text=True)
    assert sent["data"].startswith(b"%PDF") and "açık borç kalmamıştır" in sent["caption"]
    sent["filename"].encode("ascii")

    response = client.post(f"/payments/receipts/{other_id}/send", follow_redirects=True)
    assert "telefon numarası kayıtlı değil" in response.get_data(as_text=True)


def test_collection_links_point_to_collect_page(app, client):
    with app.app_context():
        pid = _doctor(previous_balance=Decimal("100.00"))
    login(client, "admin", "admin-pass")
    assert f"/payments/collect?party_id={pid}" in client.get(f"/parties/{pid}").get_data(as_text=True)
    assert f"/payments/collect?party_id={pid}" in client.get(f"/parties/{pid}/ledger").get_data(as_text=True)
    assert f"/payments/collect?party_id={pid}" in client.get("/").get_data(as_text=True)
    cards = client.get("/parties/").get_data(as_text=True)
    assert "party-card-collect" in cards
    assert "/payments/collect" in client.get("/payments/").get_data(as_text=True)


def test_ledger_uses_payment_wording(app, client):
    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 9, 5), "400")
        record_payment(_makbuz(pid, 2026, 9), payment_date=date(2026, 9, 6), amount=Decimal("100"), method="cash")
        db.session.commit()
    login(client, "admin", "admin-pass")
    html = client.get(f"/parties/{pid}/ledger?preset=all").get_data(as_text=True)
    assert "Ödenen" in html and "Ödeme TF-" in html and "Alacak" not in html


# ---------------------------------------------------------------------------
# Ay kapanışı
# ---------------------------------------------------------------------------


def test_month_close_flags_and_failed_sends(app, client):
    with app.app_context():
        ok = _doctor(name="Dr. Temiz Kurgu")
        no_phone = _doctor(name="Dr. Numarasız Kurgu", phone=None)
        spike = _doctor(name="Dr. Sıçrama Kurgu", phone="+90 555 000 20 22")
        for month in (6, 7, 8):
            _work(spike, date(2026, month, 3), "100")
        _work(spike, date(2026, 9, 3), "900")
        _work(ok, date(2026, 9, 4), "300")
        _work(no_phone, date(2026, 9, 4), "300")
        zero = _doctor(name="Dr. Sıfır Kurgu", phone="+90 555 000 20 23")
        _work(zero, date(2026, 9, 4), "0")
        failed_makbuz = _makbuz(ok, 2026, 9)
        db.session.add(
            MakbuzSendLog(
                batch_id="b1",
                makbuz_id=failed_makbuz.id,
                party_id=ok,
                doctor_name="Dr. Temiz Kurgu",
                year=2026,
                month=9,
                success=False,
                message="Numara WhatsApp'ta yok",
            )
        )
        # İş emri olan ama özeti olmayan doktor (ör. eski içe aktarım).
        orphan = _doctor(name="Dr. Özetsiz Kurgu", phone="+90 555 000 20 24")
        db.session.add(
            WorkOrder(
                party_id=orphan,
                work_date=date(2026, 9, 9),
                patient_name="Öksüz Hasta",
                apparatus_type="Plak",
                apparatus_price=Decimal("250"),
                extra_price=Decimal("0"),
                total_price=Decimal("250"),
            )
        )
        db.session.commit()

        from app.services.month_close_service import month_close

        close = month_close(2026, 9)
        issues = {row.party.name: row.issues for row in close.rows}
        assert any("Telefon" in issue for issue in issues["Dr. Numarasız Kurgu"])
        assert any("ortalamanın" in issue for issue in issues["Dr. Sıçrama Kurgu"])
        assert any("₺0,00" in issue for issue in issues["Dr. Sıfır Kurgu"])
        assert [row.party.name for row in close.failed] == ["Dr. Temiz Kurgu"]
        assert [p.name for p in close.missing] == ["Dr. Özetsiz Kurgu"]
        assert close.sent_count == 0 and close.total > 0

    login(client, "admin", "admin-pass")
    html = client.get("/makbuzlar/kapanis?year=2026&month=9").get_data(as_text=True)
    assert "Eylül 2026" in html and "Eksik özetleri oluştur" in html and "Yeniden dene" in html
    assert "Numara WhatsApp&#39;ta yok" in html or "Numara WhatsApp'ta yok" in html

    response = client.post("/makbuzlar/kapanis/olustur", data={"year": 2026, "month": 9}, follow_redirects=True)
    assert "1 doktor için aylık hesap özeti oluşturuldu" in response.get_data(as_text=True)
    with app.app_context():
        assert _makbuz(orphan, 2026, 9).grand_total == Decimal("250.00")

    assert client.get("/makbuzlar/kapanis").status_code == 200
    assert "Bu ay iş emri girilmemiş" in client.get("/makbuzlar/kapanis?year=2025&month=1").get_data(as_text=True)


def test_bulk_send_can_return_to_month_close(app, client, monkeypatch):
    from app.services.makbuz_send_queue import MakbuzSendQueue

    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 9, 4), "300")
    monkeypatch.setattr(MakbuzSendQueue, "start_batch", classmethod(lambda cls, ids: (True, "Başladı")))
    login(client, "admin", "admin-pass")
    response = client.post(
        "/makbuzlar/bulk-send", data={"year": 2026, "month": 9, "party_ids": [pid], "return_to": "close"}
    )
    assert "/makbuzlar/kapanis" in response.headers["Location"] and "sending=1" in response.headers["Location"]
    assert "close-send-progress" in client.get(response.headers["Location"]).get_data(as_text=True)


# ---------------------------------------------------------------------------
# Geçiş aktarımı
# ---------------------------------------------------------------------------


def _workbook(rows_by_sheet: dict[str, list[list]]) -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, rows in rows_by_sheet.items():
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_money_and_date_parsing():
    from app.services.migration_import_service import parse_day, parse_money

    assert parse_money("1.250,50") == Decimal("1250.50")
    assert parse_money("1,250.50") == Decimal("1250.50")
    assert parse_money("₺1.250") == Decimal("1250.00")
    assert parse_money("1250,5") == Decimal("1250.50")
    assert parse_money("1,250") == Decimal("1250.00")
    assert parse_money(99.9) == Decimal("99.90")
    assert parse_money(None) == Decimal("0.00")
    # Yazıyla girilmiş tutar sessizce sıfır olmaz, satır hatalı sayılır; "-" boş tutardır.
    assert parse_money("abc") is None
    assert parse_money("dokuz yüz") is None
    assert parse_money("-") == Decimal("0.00")
    assert parse_money("1800 TL") == Decimal("1800.00")
    assert parse_day(46371) == date(2026, 12, 15)
    assert parse_day("06.12.2026 00:00:00") == date(2026, 12, 6)
    assert parse_day("05.12.2026") == date(2026, 12, 5)
    assert parse_day(datetime(2026, 12, 5, 10, 0)) == date(2026, 12, 5)
    assert parse_day(date(2026, 12, 5)) == date(2026, 12, 5)
    assert parse_day("31.02.2026") is None


def test_migration_plan_and_apply(app):
    from app.services.migration_import_service import apply_plan, build_plan

    with app.app_context():
        pid = _doctor(name="Dr. Aktarım Kurgu", applies_kdv=True)
        paid_opening = _doctor(name="Dr. Ödemeli Kurgu", phone="+90 555 000 20 25", previous_balance=Decimal("100"))
        record_opening_balance_payment(
            db.session.get(Party, paid_opening), payment_date=date(2026, 9, 1), amount=Decimal("10"), method="cash"
        )
        db.session.commit()
        content = _workbook(
            {
                "Notlar": [["Bu sayfada başlık yok"]],
                "İşler": [
                    ["Ekim listesi"],
                    ["Tarih", "Hekim", "Hasta Adı", "Aparey", "Fiyat", "Ekstra", "Ekstra tutar", "Açıklama", "Tamir"],
                    ["05.12.2026", "Dr. Aktarım Kurgu", "deniz kurgu", "Hawley", "1.250,00", "Vida", "150", "", ""],
                    ["06.12.2026", "Dr. Aktarım Kurgu", "Ece Hayal", "Bite plate", 0, "", "", "garanti", "Evet"],
                    ["05.12.2026", "Dr. Aktarım Kurgu", "deniz kurgu", "Hawley", "1.250,00", "Vida", "150", "", ""],
                    ["xx", "Dr. Bilinmeyen", "", "", "-5", "", "", "", ""],
                    [None, None, None, None, None, None, None, None, None],
                    ["07.12.2026", "Dr. Yeni Kurgu", "Ada", "Plak", "500", "", "", "", ""],
                ],
                "Devreden": [
                    ["Doktor", "Devreden borç"],
                    ["Dr. Aktarım Kurgu", "4.000,00"],
                    ["Dr. Ödemeli Kurgu", "200"],
                ],
            }
        )
        plan = build_plan(content)
        assert plan.skipped_sheets == ["Notlar"]
        assert len(plan.ready_work) == 2  # tekrar eden satır ve hatalılar hariç
        assert plan.duplicate_count == 1
        assert plan.error_count == 3  # bilinmeyen doktor ×2 + ödemeli açılış
        assert plan.work_total == Decimal("1400.00")
        assert plan.ready_work[1].is_remake
        assert plan.opening_total == Decimal("4000.00")

        result = apply_plan(plan)
        assert result == {"doctors": 0, "work_orders": 2, "openings": 1, "periods": 1}
        assert _makbuz(pid, 2026, 12).grand_total == Decimal("1540.00")  # %10 KDV
        assert db.session.get(Party, pid).previous_balance == Decimal("4000.00")

        again = build_plan(content, create_missing_doctors=True)
        assert again.duplicate_count == 3 and again.new_doctors == ["Dr. Bilinmeyen", "Dr. Yeni Kurgu"]
        apply_plan(again)
        created = db.session.execute(db.select(Party).where(Party.name == "Dr. Yeni Kurgu")).scalar_one()
        assert len(created.work_orders) == 1


def test_migration_routes(app, client):
    with app.app_context():
        _doctor(name="Dr. Rota Kurgu")
    login(client, "admin", "admin-pass")
    assert "Geçiş aktarımı" in client.get("/parties/gecis-aktarimi").get_data(as_text=True)
    template = client.get("/parties/gecis-aktarimi/sablon.xlsx")
    assert template.data[:2] == b"PK"

    assert client.post("/parties/gecis-aktarimi", data={"action": "preview"}).status_code == 302
    broken = client.post(
        "/parties/gecis-aktarimi",
        data={"action": "preview", "file": (io.BytesIO(b"not a zip"), "x.xlsx")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "Dosya okunamadı" in broken.get_data(as_text=True)

    content = _workbook(
        {
            "İşler": [
                ["Tarih", "Doktor", "Hasta", "İşlem", "Tutar"],
                ["01.12.2026", "Dr. Rota Kurgu", "Ali", "Plak", "300"],
            ]
        }
    )
    preview = client.post(
        "/parties/gecis-aktarimi",
        data={"action": "preview", "file": (io.BytesIO(content), "liste.xlsx"), "create_missing": "on"},
        content_type="multipart/form-data",
    )
    html = preview.get_data(as_text=True)
    assert "Onayla ve aktar" in html and "Aktarılacak" in html
    token = html.split('name="token" value="', 1)[1].split('"', 1)[0]

    assert "süresi doldu" in client.post(
        "/parties/gecis-aktarimi", data={"action": "apply", "token": "0" * 32}, follow_redirects=True
    ).get_data(as_text=True)
    done = client.post(
        "/parties/gecis-aktarimi",
        data={"action": "apply", "token": token, "create_missing": "on"},
        follow_redirects=True,
    )
    assert "Aktarım tamamlandı: 1 iş emri" in done.get_data(as_text=True)

    client.post("/logout")
    login(client, "staff", "staff-pass")
    assert client.get("/parties/gecis-aktarimi").status_code in (302, 403)


# ---------------------------------------------------------------------------
# Eksik bilgi, geri al, iş emri defteri
# ---------------------------------------------------------------------------


def test_missing_fields_badge_and_filter(app, client):
    with app.app_context():
        _doctor(name="Dr. Eksiksiz Kurgu")
        kdv = _doctor(name="Dr. Faturalı Kurgu", phone="+90 555 000 20 26", applies_kdv=True)
        _doctor(name="Dr. Telefonsuz Eksik", phone=None)
        assert db.session.get(Party, kdv).missing_fields == ["e-posta", "TCKN/VKN", "vergi dairesi", "fatura ünvanı"]
    login(client, "admin", "admin-pass")
    filtered = client.get("/parties/?eksik=1").get_data(as_text=True)
    assert "Dr. Faturalı Kurgu" in filtered and "Dr. Telefonsuz Eksik" in filtered
    assert "Dr. Eksiksiz Kurgu" not in filtered.split('id="parties-results"', 1)[-1]
    assert "Eksik bilgi: e-posta, TCKN/VKN, vergi dairesi" in client.get(f"/parties/{kdv}").get_data(as_text=True)


def test_placeholder_text_is_not_an_item_name(app):
    from app.services.work_order_items import line_items

    with app.app_context():
        pid = _doctor()
        wo = WorkOrder(
            party_id=pid,
            work_date=date(2026, 9, 1),
            patient_name="Hasta",
            apparatus_type="Plak",
            extra_addons="None",
            apparatus_price=Decimal("100"),
            extra_price=Decimal("0"),
            total_price=Decimal("100"),
        )
        assert wo.extra_names == []
        assert [line.name for line in line_items(wo)] == ["Plak"]


def test_undo_delete_restores_work_order(app, client):
    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 9, 5), "700", patient="Silinen Kurgu")
        wo_id = db.session.execute(db.select(WorkOrder.id).where(WorkOrder.party_id == pid)).scalar_one()
    login(client, "admin", "admin-pass")
    deleted = client.post(f"/parties/{pid}/work-orders/{wo_id}/delete", follow_redirects=True)
    html = deleted.get_data(as_text=True)
    assert "Silinen Kurgu iş emri silindi" in html and "Geri al" in html
    with app.app_context():
        assert _makbuz(pid, 2026, 9).grand_total == Decimal("0.00")

    restored = client.post("/parties/work-orders/undo-delete", data={"next": f"/parties/{pid}"}, follow_redirects=True)
    assert "geri getirildi" in restored.get_data(as_text=True)
    with app.app_context():
        assert _makbuz(pid, 2026, 9).grand_total == Decimal("700.00")

    again = client.post("/parties/work-orders/undo-delete", data={"next": "//evil.example"}, follow_redirects=False)
    assert again.headers["Location"].endswith("/parties/work-orders")


def test_undo_delete_refuses_expired_or_locked(app, client):
    with app.app_context():
        pid = _doctor()
        _work(pid, date(2026, 9, 5), "700")
        _work(pid, date(2026, 9, 6), "300")
        wo_ids = db.session.execute(db.select(WorkOrder.id).where(WorkOrder.party_id == pid)).scalars().all()
    login(client, "admin", "admin-pass")
    client.post(f"/parties/{pid}/work-orders/{wo_ids[0]}/delete")
    with client.session_transaction() as session:
        session["undo_work_order"]["expires"] = 0
        session.modified = True
    assert "süresi doldu" in client.post("/parties/work-orders/undo-delete", follow_redirects=True).get_data(
        as_text=True
    )

    client.post(f"/parties/{pid}/work-orders/{wo_ids[1]}/delete")
    with app.app_context():
        _work(pid, date(2026, 9, 7), "500")
        record_payment(_makbuz(pid, 2026, 9), payment_date=date(2026, 9, 8), amount=Decimal("100"), method="cash")
        db.session.commit()
    locked = client.post("/parties/work-orders/undo-delete", follow_redirects=True).get_data(as_text=True)
    assert "geri getirilemedi" in locked


def test_work_order_book_groups_by_day_with_vat_totals(app, client):
    with app.app_context():
        pid = _doctor(applies_kdv=True)
        other = _doctor(name="Dr. KDVsiz Kurgu", phone="+90 555 000 20 27")
        _work(pid, date(2026, 9, 5), "1000", patient="Gün Bir")
        _work(other, date(2026, 9, 5), "500", patient="Gün Bir İki")
        _work(pid, date(2026, 9, 7), "200", patient="Gün İki")
        wo = WorkOrder(
            party_id=other,
            work_date=date(2026, 9, 7),
            patient_name="Tamir Kurgu",
            apparatus_type="",
            apparatus_price=Decimal("0"),
            extra_price=Decimal("0"),
            total_price=Decimal("0"),
            is_remake=True,
        )
        db.session.add(wo)
        db.session.commit()
    login(client, "admin", "admin-pass")
    html = client.get("/parties/work-orders?view=month&year=2026&month=9&gorunum=defter").get_data(as_text=True)
    assert html.count('class="wo-day"') == 2
    assert "₺1.700,00" in html  # KDV hariç
    assert "₺120,00" in html  # KDV
    assert "₺1.820,00" in html  # KDV dahil
    assert "KDV ₺100,00 dahil" in html and "Tamir / garanti" in html
    assert "7 Eylül" in html and "Pazartesi" in html
    empty = client.get("/parties/work-orders?view=month&year=2025&month=1").get_data(as_text=True)
    assert "Bu dönemde iş emri yok" in empty


def test_whatsapp_page_celebrates_new_connection(app, client, monkeypatch):
    from app.services.whatsapp_service import WhatsAppService

    original = WhatsAppService.get_status
    monkeypatch.setattr(
        WhatsAppService,
        "get_status",
        classmethod(lambda cls, *a, **k: {**original(*a, **k), "connected": True, "connecting": False}),
    )
    login(client, "admin", "admin-pass")
    html = client.get("/whatsapp/?baglandi=1").get_data(as_text=True)
    assert 'data-celebrate="connected"' in html and "connected-burst is-new" in html


def test_receipt_model_still_unique_per_payment(app):
    with app.app_context():
        pid = _doctor(previous_balance=Decimal("100"))
        party = db.session.get(Party, pid)
        record_party_payment(party, payment_date=date(2026, 9, 1), amount=Decimal("40"), method="cash")
        record_party_payment(party, payment_date=date(2026, 9, 2), amount=Decimal("60"), method="cash")
        db.session.commit()
        numbers = db.session.execute(db.select(Receipt.receipt_no).order_by(Receipt.id)).scalars().all()
        assert numbers[-2:] == ["TF-2026-00001", "TF-2026-00002"]
