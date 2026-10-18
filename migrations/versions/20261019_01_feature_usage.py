"""Feature usage counter (per endpoint, method and day).

Revision ID: 20261019_01
Revises: 20261018_05
"""

from alembic import op
import sqlalchemy as sa

revision = "20261019_01"
down_revision = "20261018_05"
branch_labels = None
depends_on = None


def upgrade():
    # The original adoption migration creates current metadata on empty DBs.
    if sa.inspect(op.get_bind()).has_table("feature_usage"):
        return
    op.create_table(
        "feature_usage",
        sa.Column("endpoint", sa.String(120), primary_key=True),
        sa.Column("method", sa.String(8), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_table("feature_usage")
