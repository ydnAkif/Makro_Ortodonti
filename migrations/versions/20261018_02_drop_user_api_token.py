"""Drop users.api_token_hash: the application issues no API tokens.

Revision ID: 20261018_02
Revises: 20261018_01
Create Date: 2026-10-18
"""

import sqlalchemy as sa
from alembic import op

revision = "20261018_02"
down_revision = "20261018_01"
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}


def _indexes() -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("users")}


def _uniques() -> set[str]:
    return {u["name"] for u in sa.inspect(op.get_bind()).get_unique_constraints("users") if u.get("name")}


def upgrade():
    if "api_token_hash" not in _columns():
        return
    with op.batch_alter_table("users") as batch_op:
        if "ix_users_api_token_hash" in _indexes():
            batch_op.drop_index("ix_users_api_token_hash")
        if "uq_users_api_token_hash" in _uniques():
            batch_op.drop_constraint("uq_users_api_token_hash", type_="unique")
        batch_op.drop_column("api_token_hash")


def downgrade():
    if "api_token_hash" in _columns():
        return
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("api_token_hash", sa.String(64), nullable=True))
        batch_op.create_index("ix_users_api_token_hash", ["api_token_hash"], unique=True)
