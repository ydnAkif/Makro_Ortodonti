"""Persistent notification centre and doctor reminders.

Revision ID: 20261018_03
Revises: 20261018_02
"""

from alembic import op
import sqlalchemy as sa

revision = "20261018_03"
down_revision = "20261018_02"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("parties") as batch:
        batch.add_column(sa.Column("quick_note", sa.String(280), nullable=True))
        batch.add_column(sa.Column("reminder_date", sa.Date(), nullable=True))
        batch.create_index("ix_parties_reminder_date", ["reminder_date"])
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_key", sa.String(150), nullable=False, unique=True),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("target_url", sa.String(250), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_notifications_is_active", "notifications", ["is_active"])
    op.create_table(
        "notification_reads",
        sa.Column(
            "notification_id", sa.Integer(), sa.ForeignKey("notifications.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("read_at", sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table("notification_reads")
    op.drop_index("ix_notifications_is_active", table_name="notifications")
    op.drop_table("notifications")
    with op.batch_alter_table("parties") as batch:
        batch.drop_index("ix_parties_reminder_date")
        batch.drop_column("reminder_date")
        batch.drop_column("quick_note")
