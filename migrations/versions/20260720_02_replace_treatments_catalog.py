"""Replace treatment catalog with Makro Orthodonti specific products.

Revision ID: 20260720_02
Revises: 20260720_01
Create Date: 2026-07-20

Katalog verisi tek doğru kaynaktan (`app.constants.TREATMENT_CATALOG`) okunur;
`app/models/seeds.py` de aynı listeyi kullanır, böylece iki kopya arasında
fiyat/para birimi kayması (drift) olmaz.

Devir işlemi idempotenttir: veritabanındaki katalog zaten güncel isimleri
içeriyorsa hiçbir satır silinmez veya yeniden eklenmez. Yalnızca eski/kısmi
katalog bulunduğunda silme + yeniden ekleme yapılır.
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

    catalog_names = {name for name, *_ in TREATMENT_CATALOG}
    existing_names = {row[0] for row in bind.execute(sa.text("SELECT name FROM treatments"))}
    if existing_names == catalog_names:
        # Katalog zaten güncel; silme/ekleme yapma (idempotent).
        return

    if "invoice_items" in inspector.get_table_names():
        op.execute("UPDATE invoice_items SET treatment_id = NULL WHERE treatment_id IS NOT NULL")
    # patient_treatments.treatment_id NOT NULL olduğundan boşaltılamaz; değiştirilecek
    # tedaviye işaret eden tüm satırlar önce silinmelidir, aksi halde
    # PRAGMA foreign_keys=ON bu migration'ı iptal eder.
    if "patient_treatments" in inspector.get_table_names():
        op.execute("DELETE FROM patient_treatments")
    op.execute("DELETE FROM treatments")

    treatments_table = sa.table(
        "treatments",
        sa.column("name", sa.String(200)),
        sa.column("category", sa.String(50)),
        sa.column("price_eur", sa.Numeric(12, 2)),
        sa.column("currency", sa.String(3)),
        sa.column("is_active", sa.Boolean),
        sa.column("created_at", sa.DateTime()),
        sa.column("updated_at", sa.DateTime()),
    )

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows = [
        {
            "name": name,
            "category": category,
            "price_eur": price,
            "currency": currency,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        for name, category, price, currency in TREATMENT_CATALOG
    ]
    op.bulk_insert(treatments_table, rows)


def downgrade():
    op.execute("DELETE FROM treatments")
