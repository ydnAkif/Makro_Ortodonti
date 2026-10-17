"""Add receipts (tahsilat fişi) and link every collection movement to one.

Mevcut tahsilat satırları silinmez. Her satır bir fişe bağlanır; eski sürümün
tek ödemeyi böldüğü "Aktarılan tahsilat (YYYY-MM)" / "Devreden borç tahsilatı
(YYYY-MM)" parçaları, aynı doktor, tarih, yöntem ve birkaç saniye içindeki
oluşturulma zamanıyla ana satıra eşleşiyorsa aynı fişte birleştirilir.

Revision ID: 20261018_01
Revises: 20261017_02
Create Date: 2026-10-18
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision = "20261018_01"
down_revision = "20261017_02"
branch_labels = None
depends_on = None

_SPLIT_NOTE = re.compile(r"^(?:Aktarılan tahsilat|Devreden borç tahsilatı) \((\d{4})-(\d{2})\)$")


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _as_date(value) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _as_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    try:
        return datetime.fromisoformat(str(value)).replace(tzinfo=None)
    except ValueError:
        return None


def upgrade():
    if "receipts" not in _tables():
        op.create_table(
            "receipts",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("receipt_no", sa.String(length=20), nullable=False),
            sa.Column("party_id", sa.Integer(), sa.ForeignKey("parties.id"), nullable=False),
            sa.Column("payment_date", sa.Date(), nullable=False),
            sa.Column("amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("method", sa.String(length=30), nullable=False),
            sa.Column("reference", sa.String(length=100), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_receipts_receipt_no", "receipts", ["receipt_no"], unique=True)
        op.create_index("ix_receipts_party_id", "receipts", ["party_id"])
        op.create_index("ix_receipts_payment_date", "receipts", ["payment_date"])

    for table in ("makbuz_payments", "party_payments"):
        if "receipt_id" not in _columns(table):
            with op.batch_alter_table(table) as batch_op:
                batch_op.add_column(sa.Column("receipt_id", sa.Integer(), nullable=True))
                batch_op.create_index(f"ix_{table}_receipt_id", ["receipt_id"])
                batch_op.create_foreign_key(f"fk_{table}_receipt_id", "receipts", ["receipt_id"], ["id"])

    _backfill()


def _backfill() -> None:
    bind = op.get_bind()
    rows = []
    for r in bind.execute(
        sa.text(
            "SELECT mp.id, m.party_id, m.year, m.month, mp.payment_date, mp.amount, mp.method, mp.reference, "
            "mp.notes, mp.created_at FROM makbuz_payments mp JOIN makbuzlar m ON m.id = mp.makbuz_id "
            "WHERE mp.receipt_id IS NULL"
        )
    ):
        rows.append(("makbuz_payments", *r))
    for r in bind.execute(
        sa.text(
            "SELECT id, party_id, NULL, NULL, payment_date, amount, method, reference, notes, created_at "
            "FROM party_payments WHERE receipt_id IS NULL"
        )
    ):
        rows.append(("party_payments", *r))
    if not rows:
        return

    rows.sort(key=lambda r: (_as_date(r[5]), str(r[10] or ""), r[1]))

    # Ana satırlar (bölünme notu taşımayanlar) önce fiş alır.
    groups: list[dict] = []
    mains_by_key: dict[tuple, list[dict]] = {}
    split_rows = []
    for row in rows:
        table, row_id, party_id, year, month, pay_date, amount, method, reference, notes, created_at = row
        match = _SPLIT_NOTE.match(notes or "")
        if match:
            split_rows.append((row, int(match.group(1)), int(match.group(2))))
            continue
        group = {
            "party_id": party_id,
            "payment_date": _as_date(pay_date),
            "method": method,
            "reference": reference,
            "notes": notes,
            "created_at": _as_datetime(created_at),
            "members": [(table, row_id)],
            "amount": Decimal(str(amount)),
        }
        groups.append(group)
        if table == "makbuz_payments":
            mains_by_key.setdefault((party_id, year, month, _as_date(pay_date), method), []).append(group)

    for row, year, month in split_rows:
        table, row_id, party_id, _y, _m, pay_date, amount, method, reference, notes, created_at = row
        created = _as_datetime(created_at)
        target = None
        for candidate in mains_by_key.get((party_id, year, month, _as_date(pay_date), method), []):
            if created and candidate["created_at"] and abs((created - candidate["created_at"]).total_seconds()) <= 5:
                target = candidate
                break
        if target is None:
            target = {
                "party_id": party_id,
                "payment_date": _as_date(pay_date),
                "method": method,
                "reference": reference,
                "notes": notes,
                "created_at": created,
                "members": [],
                "amount": Decimal("0.00"),
            }
            groups.append(target)
        target["members"].append((table, row_id))
        target["amount"] += Decimal(str(amount))

    groups.sort(key=lambda g: (g["payment_date"], g["created_at"] or datetime.min))
    sequence: dict[int, int] = {}
    for group in groups:
        year = group["payment_date"].year
        sequence[year] = sequence.get(year, 0) + 1
        receipt_no = f"TF-{year}-{sequence[year]:05d}"
        result = bind.execute(
            sa.text(
                "INSERT INTO receipts (receipt_no, party_id, payment_date, amount, method, reference, notes, "
                "created_at, updated_at) VALUES (:no, :party, :pdate, :amount, :method, :ref, :notes, :cat, :cat)"
            ),
            {
                "no": receipt_no,
                "party": group["party_id"],
                "pdate": group["payment_date"],
                "amount": str(group["amount"].quantize(Decimal("0.01"))),
                "method": group["method"],
                "ref": group["reference"],
                "notes": group["notes"],
                "cat": group["created_at"] or datetime.now(),
            },
        )
        receipt_id = result.lastrowid
        for table, row_id in group["members"]:
            bind.execute(
                sa.text(f"UPDATE {table} SET receipt_id = :rid WHERE id = :id"), {"rid": receipt_id, "id": row_id}
            )


def downgrade():
    for table in ("party_payments", "makbuz_payments"):
        if "receipt_id" in _columns(table):
            with op.batch_alter_table(table) as batch_op:
                batch_op.drop_constraint(f"fk_{table}_receipt_id", type_="foreignkey")
                batch_op.drop_index(f"ix_{table}_receipt_id")
                batch_op.drop_column("receipt_id")
    if "receipts" in _tables():
        op.drop_table("receipts")
