"""Invoice drafts can belong to a receipt (paid amount) instead of a monthly summary.

Revision ID: 20261019_02
Revises: 20261019_01
"""

from alembic import op
import sqlalchemy as sa

revision = "20261019_02"
down_revision = "20261019_01"
branch_labels = None
depends_on = None


def upgrade():
    columns = {c["name"]: c for c in sa.inspect(op.get_bind()).get_columns("einvoice_documents")}
    # The original adoption migration creates current metadata on empty DBs.
    if "receipt_id" in columns and columns["makbuz_id"]["nullable"]:
        return
    with op.batch_alter_table("einvoice_documents") as batch:
        batch.alter_column("makbuz_id", existing_type=sa.Integer(), nullable=True)
        if "receipt_id" not in columns:
            batch.add_column(sa.Column("receipt_id", sa.Integer(), nullable=True))
            batch.create_foreign_key("fk_einvoice_documents_receipt_id", "receipts", ["receipt_id"], ["id"])
            batch.create_unique_constraint("uq_einvoice_documents_receipt_id", ["receipt_id"])


def downgrade():
    # Fişe bağlı taslakların ayı yoktur; eski şemada tutulamazlar.
    op.execute("DELETE FROM einvoice_documents WHERE makbuz_id IS NULL")
    with op.batch_alter_table("einvoice_documents", recreate="always") as batch:
        batch.drop_column("receipt_id")
        batch.alter_column("makbuz_id", existing_type=sa.Integer(), nullable=False)
