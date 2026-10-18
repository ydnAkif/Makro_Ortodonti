"""v8 para ve veri kuralları: ödeme tarihi gösterimi, fişten fatura taslağı, sıfırlama, kullanım sayacı."""

from datetime import date
from decimal import Decimal

from app.extensions import db
from app.models.models import (
    EInvoiceDocument,
    EInvoiceSequence,
    FeatureUsage,
    Makbuz,
    Party,
    PartyType,
    Receipt,
    Settings,
    User,
    WorkOrder,
)
from app.services.party_service import PartyService
from conftest import login

SELLER = {
    "clinic_name": "Kurgu Lab",
    "tax_id": "1234567890",
    "clinic_tax_office": "Kurgu VD",
    "clinic_email": "lab@example.com",
    "clinic_address": "Kurgu Cad. 1",
}


def _setting(key: str, value: str) -> None:
    row = db.session.scalar(db.select(Settings).where(Settings.key == key))
    if row is None:
        db.session.add(Settings(key=key, value=value))
    else:
        row.value = value
    db.session.commit()


def _kdv_doctor(opening: str = "5000") -> int:
    for key, value in SELLER.items():
        _setting(key, value)
    party = Party(
        party_type=PartyType.DENTIST,
        name="Dr. Kurgu Fatura",
        phone="+90 555 000 80 80",
        applies_kdv=True,
        email="dr@example.com",
        tax_id="11111111111",
        tax_office="Kurgu VD",
        billing_title="Dr. Kurgu Fatura",
        address="Kurgu Sok. 2",
        previous_balance=Decimal(opening),
    )
    db.session.add(party)
    db.session.commit()
    return party.id


def test_payment_to_opening_debt_shows_as_received_and_invoices_paid_amount(app, client):
    """Açılış borcu 5.000, bu ay iş 1.800, ödeme 3.000: ödeme açılış borcuna düşer ama bu ay alınmış görünür
    ve ödenen kadar (KDV dahil) fatura taslağı hazırlanır."""
    from app.services.einvoice_service import delete_receipt_draft, prepare_receipt_document
    from app.services.makbuz_account_service import record_party_payment, received_between, void_receipt

    today = date.today()
    with app.app_context():
        pid = _kdv_doctor()
        PartyService.create_work_order(
            pid,
            {
                "work_date": today.isoformat(),
                "patient_name": "Hasta",
                "apparatus_type": "Hawley",
                "apparatus_price": "1800",
            },
        )
        party = db.session.get(Party, pid)
        receipt = record_party_payment(party, payment_date=today, amount=Decimal("3000"), method="cash")
        db.session.commit()
        month = db.session.scalar(db.select(Makbuz).where(Makbuz.party_id == pid))
        assert party.previous_balance_outstanding == Decimal("2000.00")  # önce açılış borcu
        assert month.collected_amount == Decimal("0.00")
        assert received_between(pid, today.replace(day=1), today) == Decimal("3000.00")

        draft = prepare_receipt_document(receipt)
        db.session.commit()
        import json

        payload = json.loads(draft.payload_json)
        assert (payload["subtotal"], payload["vat_amount"], payload["payable"]) == ("2727.27", "272.73", "3000.00")
        assert draft.receipt_id == receipt.id and draft.makbuz_id is None

        void_receipt(receipt)
        db.session.commit()
        assert db.session.get(EInvoiceDocument, draft.id).status == "stale"

        number = delete_receipt_draft(receipt)
        db.session.commit()
        assert number.endswith("000000001")
        assert db.session.get(EInvoiceSequence, ("MKR", date.today().year)).last_number == 0

    login(client, "admin", "admin-pass")
    html = client.get(f"/makbuzlar/{pid}?year={today.year}&month={today.month}").get_data(as_text=True)
    assert "Bu ay alınan ödeme" in html


def test_payment_mode_prepares_draft_automatically_and_never_blocks_payment(app):
    from app.services.makbuz_account_service import record_party_payment

    with app.app_context():
        pid = _kdv_doctor(opening="1000")
        _setting("einvoice_auto_mode", "payment")
        party = db.session.get(Party, pid)
        receipt = record_party_payment(party, payment_date=date.today(), amount=Decimal("1000"), method="cash")
        db.session.commit()
        assert db.session.scalar(db.select(EInvoiceDocument).where(EInvoiceDocument.receipt_id == receipt.id))

        party.address = ""  # eksik fatura bilgisi: taslak hazırlanamaz ama ödeme kaydedilir
        party.previous_balance = Decimal("1500")
        db.session.commit()
        second = record_party_payment(party, payment_date=date.today(), amount=Decimal("200"), method="cash")
        db.session.commit()
        assert second.id and not db.session.scalar(
            db.select(EInvoiceDocument).where(EInvoiceDocument.receipt_id == second.id)
        )


def test_reset_requires_phrase_takes_backup_and_keeps_master_data(app, client):
    with app.app_context():
        pid = _kdv_doctor(opening="700")
        PartyService.create_work_order(
            pid, {"work_date": "2026-11-03", "patient_name": "H", "apparatus_type": "X", "apparatus_price": "100"}
        )
    login(client, "admin", "admin-pass")
    html = client.post("/settings/sifirla", data={"confirm_phrase": "sil"}, follow_redirects=True).get_data(
        as_text=True
    )
    assert "Hiçbir veri silinmedi" in html
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(WorkOrder.id))) == 1

    html = client.post(
        "/settings/sifirla", data={"confirm_phrase": "sıfırla", "reset_opening": "on"}, follow_redirects=True
    ).get_data(as_text=True)
    assert "Önce yedek alındı" in html
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(WorkOrder.id))) == 0
        assert db.session.scalar(db.select(db.func.count(Makbuz.id))) == 0
        assert db.session.get(Party, pid).previous_balance == Decimal("0.00")
        assert db.session.scalar(db.select(db.func.count(User.id))) >= 1
        assert db.session.get(Party, pid) is not None  # doktorlar istenmedikçe kalır
    from app.services.backup_service import list_backups

    with app.app_context():
        assert list_backups()

    client.post("/settings/sifirla", data={"confirm_phrase": "SIFIRLA", "delete_doctors": "on"})
    with app.app_context():
        assert db.session.get(Party, pid) is None
        assert db.session.scalar(db.select(db.func.count(Receipt.id))) == 0


def test_usage_counter_can_be_turned_off(app, client):
    from app.services import usage_service

    login(client, "admin", "admin-pass")

    def total() -> int:
        usage_service.maybe_flush(app, force=True)
        with app.app_context():
            return db.session.scalar(db.select(db.func.coalesce(db.func.sum(FeatureUsage.count), 0)))

    client.get("/")
    before = total()
    assert before > 0
    client.post("/settings/update", data={"usage_tracking": "false"})
    off = total()
    client.get("/")
    client.post("/settings/kullanim/olay", json={"event": "ui:palette"})
    assert total() == off
    assert "kapalı" in client.get("/settings/kullanim").get_data(as_text=True)
    client.post("/settings/update", data={"usage_tracking": "true"})
    client.get("/")
    assert total() > off
