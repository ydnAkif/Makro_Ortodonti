"""Rename provider fields without data loss; add neutral preparation storage.

Revision ID: 20261018_04
Revises: 20261018_03
"""

from alembic import op
import sqlalchemy as sa

revision = "20261018_04"
down_revision = "20261018_03"
branch_labels = None
depends_on = None

FIELDS = {
    "invoice_no": sa.String(64),
    "ettn": sa.String(64),
    "status": sa.String(30),
    "sent_at": sa.DateTime(),
    "error": sa.Text(),
}


def upgrade():
    inspector = sa.inspect(op.get_bind())
    columns = {c["name"] for c in inspector.get_columns("makbuzlar")}
    with op.batch_alter_table("makbuzlar") as batch:
        for name, kind in FIELDS.items():
            old, new = f"luca_{name}", f"einvoice_{name}"
            if old in columns and new in columns:
                # Fresh adoption can contain both historical and current fields.
                op.execute(sa.text(f"UPDATE makbuzlar SET {new} = COALESCE({new}, {old})"))
                batch.drop_column(old)
            elif old in columns:
                batch.alter_column(old, new_column_name=new, existing_type=kind)
    if inspector.has_table("einvoice_sequences") and inspector.has_table("einvoice_documents"):
        return
    op.create_table(
        "einvoice_sequences",
        sa.Column("prefix", sa.String(3), primary_key=True),
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("last_number", sa.Integer(), nullable=False),
    )
    op.create_table(
        "einvoice_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("makbuz_id", sa.Integer(), sa.ForeignKey("makbuzlar.id"), nullable=False, unique=True),
        sa.Column("invoice_no", sa.String(16), nullable=False, unique=True),
        sa.Column("ettn", sa.String(36), nullable=False, unique=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table("einvoice_documents")
    op.drop_table("einvoice_sequences")
    with op.batch_alter_table("makbuzlar") as batch:
        for name, kind in FIELDS.items():
            batch.alter_column(f"einvoice_{name}", new_column_name=f"luca_{name}", existing_type=kind)
