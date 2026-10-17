"""Replace treatment catalog with Makro Orthodonti specific products.

Revision ID: 20260720_02
Revises: 20260720_01
Create Date: 2026-07-20

Katalog verisi tek doğru kaynaktan (`app.constants.TREATMENT_CATALOG`) okunur;
`app/models/seeds.py` de aynı listeyi kullanır, böylece iki kopya arasında
fiyat/para birimi kayması (drift) olmaz.

İşlem **idempotent ve yıkıcı değildir**: hiçbir tedavi satırı SİLİNMEZ.
- Standart katalog adlarının tamamı zaten mevcutsa (kliniğin eklediği özel
  tedaviler dahil) hiçbir şey yapılmaz.
- Eksikse, standart satırlar ada göre güncellenir (id korunur) ve yalnızca hiç
  bulunmayan standart kayıtlar eklenir.

Böylece UI veya Excel içe aktarma ile eklenen **özel tedaviler hiçbir koşulda
silinmez**; ayrıca satır kimlikleri korunduğu için bunlara bağlı kayıtlar
bozulmaz.
"""

from alembic import op
import sqlalchemy as sa

from app.constants import TREATMENT_CATALOG

revision = "20260720_02"
down_revision = "20260720_01"
branch_labels = None
depends_on = None


def upgrade():
    from datetime import datetime, timezone

    from sqlalchemy import inspect

    bind = op.get_bind()
    inspector = inspect(bind)

    if "treatments" not in inspector.get_table_names():
        return

    treatments_table = sa.table(
        "treatments",
        sa.column("id", sa.Integer),
        sa.column("name", sa.String(200)),
        sa.column("category", sa.String(50)),
        sa.column("price_eur", sa.Numeric(12, 2)),
        sa.column("currency", sa.String(3)),
        sa.column("is_active", sa.Boolean),
        sa.column("created_at", sa.DateTime()),
        sa.column("updated_at", sa.DateTime()),
    )

    existing_ids = {
        name: row_id for name, row_id in bind.execute(sa.select(treatments_table.c.name, treatments_table.c.id))
    }
    catalog_names = {name for name, *_ in TREATMENT_CATALOG}

    # Standart katalog tamamen mevcutsa (özel tedaviler olsa bile) dokunma.
    if catalog_names.issubset(existing_ids):
        return

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    to_insert: list[dict] = []
    for name, category, price, currency in TREATMENT_CATALOG:
        values = {
            "category": category,
            "price_eur": price,
            "currency": currency,
            "is_active": True,
            "updated_at": now,
        }
        if name in existing_ids:
            # Var olan standart satırı yerinde güncelle (id ve varsa bağlı kayıtlar korunur).
            bind.execute(treatments_table.update().where(treatments_table.c.id == existing_ids[name]).values(**values))
        else:
            to_insert.append({"name": name, "created_at": now, **values})

    if to_insert:
        op.bulk_insert(treatments_table, to_insert)


def downgrade():
    """Geri alınacak yıkıcı bir işlem yoktur; veri kaybını önlemek için no-op."""
