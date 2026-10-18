"""Toplu bakiyeler, tek sorgu ve mevcut URL sözleşmesi."""

from datetime import date
from decimal import Decimal

from sqlalchemy import event

from app.extensions import db
from app.models.models import Makbuz, MakbuzPayment, Party, PartyPayment, PartyType
from app.services.makbuz_account_service import balances_for, party_balance
from conftest import login


def test_grouped_balances_match_reference_and_use_one_query(app):
    with app.app_context():
        doctors = [
            Party(name=f"Dr. Kurgu Bakiye {i}", party_type=PartyType.DENTIST, previous_balance=100) for i in range(8)
        ]
        db.session.add_all(doctors)
        db.session.flush()
        for i, doctor in enumerate(doctors):
            for month in (1, 2):
                summary = Makbuz(party_id=doctor.id, year=2026, month=month, subtotal=100, grand_total=110)
                db.session.add(summary)
                db.session.flush()
                if i % 4 == 0:
                    summary.paid_amount = Decimal("50")  # Legacy fallback, no payment rows.
                elif i % 4 == 1:
                    summary.paid_amount = Decimal("100")  # Must ignore when entries exist.
                    db.session.add(MakbuzPayment(makbuz_id=summary.id, payment_date=date.today(), amount=20))
                elif i % 4 == 2:
                    db.session.add(MakbuzPayment(makbuz_id=summary.id, payment_date=date.today(), amount=150))
            if i % 2:
                db.session.add(PartyPayment(party_id=doctor.id, payment_date=date.today(), amount=150))
        db.session.commit()
        expected = {p.id: party_balance(p) for p in doctors}
        queries = []

        def record(_conn, _cursor, statement, _parameters, _context, _many):
            queries.append(statement)

        event.listen(db.engine, "before_cursor_execute", record)
        try:
            assert balances_for(list(expected) + list(expected)) == expected
            assert len(queries) == 1
            assert balances_for([]) == {}
            assert len(queries) == 1
            assert balances_for([-1]) == {}
        finally:
            event.remove(db.engine, "before_cursor_execute", record)


def test_split_blueprints_preserve_urls(client):
    login(client, "admin", "admin-pass")
    for path in ("/parties/work-orders", "/parties/work-orders/new", "/parties/gecis-aktarimi", "/parties/1/ledger"):
        assert client.get(path).status_code == 200, path
