"""Tedavi kataloğunun tek doğru kaynaktan geldiğini doğrular.

Katalog verisi yalnızca `app.constants`'ta tanımlıdır; hem `seeds.py` hem de
`20260720_02` migration'ı oradan okur. Bu testler ileride iki kopya arasında
kayma (drift) oluşmasını ve migration'ın özel tedavileri silmesini engeller.
"""

from decimal import Decimal
import importlib.util
from pathlib import Path

import pytest

from app.constants import ANA_ISLEMLER, EKSTRA_ISLEMLER, TREATMENT_CATALOG
from app.models.models import TreatmentCategory

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1] / "migrations" / "versions" / "20260720_02_replace_treatments_catalog.py"
)


def test_catalog_uses_valid_categories():
    categories = {category for _, category, _, _ in TREATMENT_CATALOG}
    assert categories == {TreatmentCategory.ANA_ISLEMLER, TreatmentCategory.EKSTRA_ISLEMLER}


def test_catalog_names_are_unique():
    names = [name for name, *_ in TREATMENT_CATALOG]
    assert len(names) == len(set(names))
    assert len(TREATMENT_CATALOG) == len(ANA_ISLEMLER) + len(EKSTRA_ISLEMLER)


def test_catalog_prices_are_positive():
    assert all(price > 0 for _, _, price, _ in TREATMENT_CATALOG)


def test_z_zemberek_price_matches_production():
    # Regresyon: eski seeds sürümü 100.00 yazıyordu; üretim/migration değeri 30.00.
    zemberek = [row for row in EKSTRA_ISLEMLER if row[0] == "Z Zemberek, Finger Spring Vs."]
    assert zemberek == [("Z Zemberek, Finger Spring Vs.", Decimal("30.00"), "TL")]


def test_seed_sample_data_inserts_catalog(app):
    from app.extensions import db
    from app.models.database import seed_sample_data
    from app.models.models import Treatment, User

    with app.app_context():
        db.session.execute(db.text("PRAGMA foreign_keys = OFF"))
        db.session.execute(db.delete(Treatment))
        db.session.execute(db.delete(User))
        db.session.commit()
        db.session.execute(db.text("PRAGMA foreign_keys = ON"))

        seed_sample_data()
        names = {t.name for t in db.session.execute(db.select(Treatment)).scalars().all()}

    assert names == {name for name, *_ in TREATMENT_CATALOG}


# ---------------------------------------------------------------------------
# Migration: `20260720_02` yıkıcı olmamalı (özel tedavileri silmemelidir)
# ---------------------------------------------------------------------------
class _FakeAlembicOp:
    """Minimal `op` vekili — migration yalnızca get_bind + bulk_insert kullanır."""

    def __init__(self, bind):
        self._bind = bind

    def get_bind(self):
        return self._bind

    def bulk_insert(self, table, rows):
        self._bind.execute(table.insert(), rows)


def _load_catalog_migration():
    spec = importlib.util.spec_from_file_location("mig_20260720_02", _MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def catalog_db(tmp_path):
    """Boş `treatments` şemasına sahip izole SQLite motoru (kullanım sonrası dispose)."""
    from sqlalchemy import create_engine

    from app.models.base import Base
    from app.models.models import Treatment

    engine = create_engine(f"sqlite:///{tmp_path / 'catalog.db'}")
    Base.metadata.create_all(engine)
    try:
        yield engine, Treatment
    finally:
        engine.dispose()


def _run_migration(engine):
    migration = _load_catalog_migration()
    with engine.begin() as conn:
        migration.op = _FakeAlembicOp(conn)
        migration.upgrade()


def _treatment_names(engine) -> set[str]:
    from sqlalchemy import text

    with engine.connect() as conn:
        return {row[0] for row in conn.execute(text("SELECT name FROM treatments"))}


def test_migration_keeps_custom_treatments_when_catalog_complete(catalog_db):
    from sqlalchemy.orm import Session

    engine, Treatment = catalog_db
    with Session(engine) as session:
        session.add_all(
            [
                Treatment(name=name, category=category, price_eur=price, currency=currency)
                for name, category, price, currency in TREATMENT_CATALOG
            ]
        )
        session.add(
            Treatment(name="Özel Klinik Apareyi", category="ana_islemler", price_eur=Decimal("1234.00"), currency="TL")
        )
        session.commit()

    _run_migration(engine)

    names = _treatment_names(engine)
    assert "Özel Klinik Apareyi" in names
    assert {name for name, *_ in TREATMENT_CATALOG}.issubset(names)


def test_migration_never_deletes_rows_when_catalog_partial(catalog_db):
    """Katalog eksik/karışık olsa bile mevcut (özel) satırlar silinmemeli."""
    from sqlalchemy.orm import Session

    engine, Treatment = catalog_db
    first = ANA_ISLEMLER[0]
    with Session(engine) as session:
        session.add(Treatment(name=first[0], category="ana_islemler", price_eur=first[1], currency=first[2]))
        session.add(
            Treatment(name="Özel Klinik Apareyi", category="ana_islemler", price_eur=Decimal("999.00"), currency="TL")
        )
        session.commit()

    _run_migration(engine)

    names = _treatment_names(engine)
    assert "Özel Klinik Apareyi" in names
    assert {name for name, *_ in TREATMENT_CATALOG}.issubset(names)


def test_migration_is_idempotent(catalog_db):
    engine, _Treatment = catalog_db

    _run_migration(engine)
    _run_migration(engine)  # ikinci çalıştırma hata vermemeli / satır çoğaltmamalı

    names = _treatment_names(engine)
    assert names == {name for name, *_ in TREATMENT_CATALOG}
