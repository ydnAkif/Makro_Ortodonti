from types import SimpleNamespace
import sys

from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect

from app import create_app
from app.extensions import db
from app.models.models import Makbuz, Party, PartyType
from app.services.makbuz_account_service import balances_for


def test_waitress_entry_point_has_one_app_and_no_reloader(monkeypatch):
    import serve

    captured = []
    sentinel = object()
    monkeypatch.setattr(serve, "create_app", lambda: sentinel)
    monkeypatch.setenv("HOST", "127.0.0.1")
    monkeypatch.setenv("PORT", "5017")
    monkeypatch.setitem(
        sys.modules, "waitress", SimpleNamespace(serve=lambda app, **kwargs: captured.append((app, kwargs)))
    )
    serve.main()
    assert captured == [(sentinel, {"host": "127.0.0.1", "port": 5017, "threads": 4})]


def test_fresh_migration_and_round_trip_preserve_values(tmp_path):
    class Config:
        TESTING = True
        SECRET_KEY = "migration-test-only"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'fresh.db'}"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        SCHEDULER_ENABLED = False
        WHATSAPP_AUTO_CONNECT = False

    application = create_app(Config)
    with application.app_context():
        upgrade()
        party = Party(name="Dr. Migration Kurgu", party_type=PartyType.DENTIST, previous_balance=100)
        db.session.add(party)
        db.session.flush()
        summary = Makbuz(
            party_id=party.id,
            year=2026,
            month=9,
            subtotal=100,
            grand_total=110,
            einvoice_invoice_no="KURGU-ESKI",
            einvoice_ettn="kurgu-ettn",
            einvoice_status="pending",
            einvoice_error="kurgu",
        )
        db.session.add(summary)
        db.session.commit()
        ids = [party.id]
        before = balances_for(ids)
        db.session.remove()
        downgrade(revision="20261018_02")
        values = db.session.execute(
            db.text("SELECT luca_invoice_no,luca_ettn,luca_status,luca_error FROM makbuzlar")
        ).one()
        assert tuple(values) == ("KURGU-ESKI", "kurgu-ettn", "pending", "kurgu")
        db.session.remove()
        upgrade()
        assert before == balances_for(ids)
        columns = {column["name"] for column in inspect(db.engine).get_columns("makbuzlar")}
        assert "einvoice_ettn" in columns and not any(c.startswith("luca_") for c in columns)
        summary = db.session.scalar(db.select(Makbuz))
        assert summary.einvoice_invoice_no == "KURGU-ESKI" and summary.einvoice_error == "kurgu"
        assert db.session.execute(db.text("PRAGMA integrity_check")).scalar_one() == "ok"
        db.session.remove()
        db.engine.dispose()
