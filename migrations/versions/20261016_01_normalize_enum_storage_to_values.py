"""Normalize SQLAlchemy Enum columns from member names to member values.

The ``SQLEnum(...)`` columns on ``Party.party_type``, ``InvoiceItem.item_type``
and ``Payment.method`` were switched to ``values_callable=...`` so that the
database stores the lowercase *values* (``dentist``) instead of the uppercase
member *names* (``DENTIST``).

Databases created before that change still hold the old name-format rows, which
made every read raise ``LookupError: 'DENTIST' is not among the defined enum
values``. This migration rewrites the affected rows in place.

Idempotent: rows that are already stored as values are left untouched, and the
``upgrade()``/``downgrade()`` pair can be re-applied safely.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261016_01"
down_revision = "20260727_04"
branch_labels = None
depends_on = None


# (table, column, {old_stored_name: new_stored_value})
_ENUM_VALUE_MIGRATIONS = [
    (
        "parties",
        "party_type",
        {
            "DENTIST": "dentist",
            "PATIENT": "patient",
            "DENTIST_CUSTOMER": "dentist_customer",
            "COMPANY_CUSTOMER": "company_customer",
        },
    ),
    (
        "invoice_items",
        "item_type",
        {
            "TREATMENT": "treatment",
            "PRODUCT": "product",
            "SERVICE": "service",
            "LAB": "lab",
            "CUSTOM": "custom",
        },
    ),
    (
        "payments",
        "method",
        {
            "CASH": "cash",
            "CARD": "card",
            "TRANSFER": "transfer",
            "CHECK": "check",
            "OTHER": "other",
        },
    ),
]


def _has_column(bind, table, column) -> bool:
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return False
    return column in {col["name"] for col in inspector.get_columns(table)}


def _convert(bind, table, column, mapping) -> None:
    if not _has_column(bind, table, column):
        return
    for old, new in mapping.items():
        op.execute(
            sa.text(f'UPDATE "{table}" SET "{column}" = :new WHERE "{column}" = :old').bindparams(
                new=new, old=old
            )
        )


def upgrade():
    bind = op.get_bind()
    for table, column, mapping in _ENUM_VALUE_MIGRATIONS:
        _convert(bind, table, column, mapping)


def downgrade():
    bind = op.get_bind()
    for table, column, mapping in _ENUM_VALUE_MIGRATIONS:
        _convert(bind, table, column, {new: old for old, new in mapping.items()})