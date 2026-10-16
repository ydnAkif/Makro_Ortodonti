"""Tedavi kataloğunun tek doğru kaynaktan geldiğini doğrular.

Katalog verisi yalnızca `app.constants`'ta tanımlıdır; hem `seeds.py` hem de
`20260720_02` migration'ı oradan okur. Bu testler ileride iki kopya arasında
kayma (drift) oluşmasını engeller.
"""

from decimal import Decimal

from app.constants import ANA_ISLEMLER, EKSTRA_ISLEMLER, TREATMENT_CATALOG
from app.models.models import TreatmentCategory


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
