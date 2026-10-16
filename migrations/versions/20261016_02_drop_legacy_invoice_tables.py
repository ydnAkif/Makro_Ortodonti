"""Drop the pre-v3 EUR invoice tables.

Revision ID: 20261016_02
Revises: 20261016_01
Create Date: 2026-10-16

`invoices`, `invoice_items`, `payments`, `patients` and `patient_treatments`
belong to the retired EUR invoice design. The active flow is
WorkOrder -> Makbuz (Aylik Hesap Ozeti) -> MakbuzPayment / PartyPayment.

Safety: ``upgrade()`` refuses to drop anything while any of these tables still
holds rows, so legacy data can never be destroyed silently. ``downgrade()``
recreates the (empty) tables so the schema history stays reversible; it cannot
restore rows.
"""

from alembic import op
import sqlalchemy as sa

revision = "20261016_02"
down_revision = "20261016_01"
branch_labels = None
depends_on = None

# Child tables first so foreign keys never block a drop.
_DROP_ORDER = ["payments", "invoice_items", "invoices", "patient_treatments", "patients"]


def _timestamps():
    return [
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    ]


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    non_empty = {}
    for table in _DROP_ORDER:
        if table in existing:
            count = bind.execute(sa.text(f'SELECT COUNT(*) FROM "{table}"')).scalar() or 0
            if count:
                non_empty[table] = count
    if non_empty:
        details = ", ".join(f"{name}={count}" for name, count in non_empty.items())
        raise RuntimeError(
            "Eski fatura tabloları boş değil, silme işlemi iptal edildi "
            f"({details}). Verileri yedekleyip gözden geçirdikten sonra elle temizleyin."
        )

    for table in _DROP_ORDER:
        if table in existing:
            op.drop_table(table)


def downgrade():
    op.create_table(
        "patients",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("phone", sa.String(20)),
        sa.Column("email", sa.String(200)),
        sa.Column("address", sa.Text()),
        sa.Column("date_of_birth", sa.Date()),
        sa.Column("notes", sa.Text()),
        sa.Column("treatment_status", sa.String(30), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("party_id", sa.Integer(), sa.ForeignKey("parties.id")),
        *_timestamps(),
        sa.Column("is_deleted", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("first_name", "last_name", "phone", name="uq_patient_identity"),
    )
    op.create_index("ix_patients_phone", "patients", ["phone"])
    op.create_index("ix_patients_is_active", "patients", ["is_active"])
    op.create_index("ix_patients_treatment_status", "patients", ["treatment_status"])
    op.create_index("ix_patients_is_deleted", "patients", ["is_deleted"])
    op.create_index("ix_patients_party_id", "patients", ["party_id"])

    op.create_table(
        "patient_treatments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id")),
        sa.Column("party_id", sa.Integer(), sa.ForeignKey("parties.id"), nullable=False),
        sa.Column("treatment_id", sa.Integer(), sa.ForeignKey("treatments.id"), nullable=False),
        sa.Column("treatment_date", sa.Date(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("price_override_eur", sa.Numeric(12, 2)),
        sa.Column("is_completed", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_patient_treatments_party_id", "patient_treatments", ["party_id"])
    op.create_index("ix_patient_treatments_treatment_date", "patient_treatments", ["treatment_date"])
    op.create_index("ix_patient_treatments_treatment_id", "patient_treatments", ["treatment_id"])
    op.create_index("ix_patient_treatments_patient_id", "patient_treatments", ["patient_id"])

    op.create_table(
        "invoices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id")),
        sa.Column("party_id", sa.Integer(), sa.ForeignKey("parties.id")),
        sa.Column("invoice_number", sa.String(30), nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date()),
        sa.Column("total_eur", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_try", sa.Numeric(14, 2), nullable=False),
        sa.Column("exchange_rate", sa.Numeric(12, 4), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("is_deleted", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("invoice_number", name="uq_invoice_number"),
    )
    op.create_index("ix_invoices_invoice_date", "invoices", ["invoice_date"])
    op.create_index("ix_invoices_party_id", "invoices", ["party_id"])
    op.create_index("ix_invoices_patient_id", "invoices", ["patient_id"])
    op.create_index("ix_invoices_is_deleted", "invoices", ["is_deleted"])
    op.create_index("ix_invoices_invoice_number", "invoices", ["invoice_number"], unique=True)
    op.create_index("ix_invoices_status", "invoices", ["status"])

    op.create_table(
        "invoice_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_type", sa.String(9), nullable=False),
        sa.Column("treatment_id", sa.Integer(), sa.ForeignKey("treatments.id")),
        sa.Column("reference_id", sa.Integer()),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_eur", sa.Numeric(12, 2), nullable=False),
        sa.Column("unit_price_try", sa.Numeric(14, 2), nullable=False),
        sa.Column("vat_rate", sa.Numeric(5, 2), nullable=False),
        sa.Column("discount_type", sa.String(20)),
        sa.Column("discount_value", sa.Numeric(12, 2), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_invoice_items_treatment_id", "invoice_items", ["treatment_id"])
    op.create_index("ix_invoice_items_invoice_id", "invoice_items", ["invoice_id"])

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("invoices.id"), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("amount_eur", sa.Numeric(14, 2), nullable=False),
        sa.Column("amount_try", sa.Numeric(14, 2), nullable=False),
        sa.Column("exchange_rate", sa.Numeric(12, 4), nullable=False),
        sa.Column("method", sa.String(8), nullable=False),
        sa.Column("reference", sa.String(100)),
        sa.Column("notes", sa.Text()),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payments_payment_date", "payments", ["payment_date"])
    op.create_index("ix_payments_invoice_id", "payments", ["invoice_id"])
