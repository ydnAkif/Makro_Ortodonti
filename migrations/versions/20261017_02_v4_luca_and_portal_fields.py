"""Add v4 Luca e-Entegrator, notification channel, and dentist portal fields.

Revision ID: 20261017_02
Revises: 20261017_01
Create Date: 2026-10-17
"""

from alembic import op
import sqlalchemy as sa


revision = "20261017_02"
down_revision = "20261017_01"
branch_labels = None
depends_on = None


def _column_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if table_name not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table_name)}


def upgrade():
    party_cols = _column_names("parties")
    with op.batch_alter_table("parties") as batch_op:
        if "tax_office" not in party_cols:
            batch_op.add_column(sa.Column("tax_office", sa.String(length=100), nullable=True))
        if "billing_title" not in party_cols:
            batch_op.add_column(sa.Column("billing_title", sa.String(length=200), nullable=True))
        if "notification_channel" not in party_cols:
            batch_op.add_column(
                sa.Column("notification_channel", sa.String(length=20), nullable=False, server_default="whatsapp")
            )

    makbuz_cols = _column_names("makbuzlar")
    with op.batch_alter_table("makbuzlar") as batch_op:
        if "luca_invoice_no" not in makbuz_cols:
            batch_op.add_column(sa.Column("luca_invoice_no", sa.String(length=64), nullable=True))
        if "luca_ettn" not in makbuz_cols:
            batch_op.add_column(sa.Column("luca_ettn", sa.String(length=64), nullable=True))
        if "luca_status" not in makbuz_cols:
            batch_op.add_column(sa.Column("luca_status", sa.String(length=30), nullable=True))
        if "luca_sent_at" not in makbuz_cols:
            batch_op.add_column(sa.Column("luca_sent_at", sa.DateTime(), nullable=True))
        if "luca_error" not in makbuz_cols:
            batch_op.add_column(sa.Column("luca_error", sa.Text(), nullable=True))

    user_cols = _column_names("users")
    with op.batch_alter_table("users") as batch_op:
        if "party_id" not in user_cols:
            batch_op.add_column(sa.Column("party_id", sa.Integer(), nullable=True))
            batch_op.create_index("ix_users_party_id", ["party_id"], unique=False)


def downgrade():
    user_cols = _column_names("users")
    with op.batch_alter_table("users") as batch_op:
        if "party_id" in user_cols:
            batch_op.drop_index("ix_users_party_id")
            batch_op.drop_column("party_id")

    makbuz_cols = _column_names("makbuzlar")
    with op.batch_alter_table("makbuzlar") as batch_op:
        for col in ("luca_error", "luca_sent_at", "luca_status", "luca_ettn", "luca_invoice_no"):
            if col in makbuz_cols:
                batch_op.drop_column(col)

    party_cols = _column_names("parties")
    with op.batch_alter_table("parties") as batch_op:
        for col in ("notification_channel", "billing_title", "tax_office"):
            if col in party_cols:
                batch_op.drop_column(col)
