"""Add is_remake to work_orders and drop unused legacy STI columns from parties.

Revision ID: 20261017_01
Revises: 20261016_02
Create Date: 2026-10-17
"""

from alembic import op
import sqlalchemy as sa

revision = "20261017_01"
down_revision = "20261016_02"
branch_labels = None
depends_on = None

_UNUSED_PARTY_COLUMNS = (
    "first_name",
    "last_name",
    "date_of_birth",
    "treatment_status",
    "contact_person",
    "contact_phone",
    "referred_by_id",
)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "work_orders" in tables:
        wo_cols = {c["name"] for c in inspector.get_columns("work_orders")}
        if "is_remake" not in wo_cols:
            with op.batch_alter_table("work_orders") as batch:
                batch.add_column(sa.Column("is_remake", sa.Boolean(), nullable=False, server_default=sa.text("0")))

    if "parties" in tables:
        party_cols = {c["name"] for c in inspector.get_columns("parties")}
        party_indexes = {idx["name"] for idx in inspector.get_indexes("parties") if idx.get("name")}
        to_drop = [col for col in _UNUSED_PARTY_COLUMNS if col in party_cols]
        if to_drop:
            with op.batch_alter_table("parties") as batch:
                for idx_name in ("ix_parties_treatment_status", "ix_parties_referred_by_id"):
                    if idx_name in party_indexes:
                        batch.drop_index(idx_name)
                for col in to_drop:
                    batch.drop_column(col)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "parties" in tables:
        party_cols = {c["name"] for c in inspector.get_columns("parties")}
        with op.batch_alter_table("parties") as batch:
            if "first_name" not in party_cols:
                batch.add_column(sa.Column("first_name", sa.String(100), nullable=True))
            if "last_name" not in party_cols:
                batch.add_column(sa.Column("last_name", sa.String(100), nullable=True))
            if "date_of_birth" not in party_cols:
                batch.add_column(sa.Column("date_of_birth", sa.Date(), nullable=True))
            if "treatment_status" not in party_cols:
                batch.add_column(sa.Column("treatment_status", sa.String(30), nullable=False, server_default="active"))
            if "contact_person" not in party_cols:
                batch.add_column(sa.Column("contact_person", sa.String(150), nullable=True))
            if "contact_phone" not in party_cols:
                batch.add_column(sa.Column("contact_phone", sa.String(20), nullable=True))
            if "referred_by_id" not in party_cols:
                batch.add_column(sa.Column("referred_by_id", sa.Integer(), nullable=True))

    if "work_orders" in tables:
        wo_cols = {c["name"] for c in inspector.get_columns("work_orders")}
        if "is_remake" in wo_cols:
            with op.batch_alter_table("work_orders") as batch:
                batch.drop_column("is_remake")
